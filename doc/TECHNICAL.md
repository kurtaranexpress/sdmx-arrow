# SDMX Arrow — technical documentation

Version 0.1 (release candidate, not released). This document explains how the
extension is built, how it behaves and how it was verified. The normative
description of the bytes on the wire is the
[flat v1 wire specification](spec/SDMX-ARROW-FLAT-V1.md); where the two
differ, the specification wins. Installation steps are in the
[installation and rollback guide](release/arrow-v0.1/INSTALL-ROLLBACK.md).

**Contents**

1. [Purpose and scope](#1-purpose-and-scope)
2. [Architecture](#2-architecture)
3. [Request lifecycle](#3-request-lifecycle)
4. [Components](#4-components)
5. [Wire format](#5-wire-format)
6. [Content negotiation and profiles](#6-content-negotiation-and-profiles)
7. [Failure semantics](#7-failure-semantics)
8. [Deployment gate](#8-deployment-gate)
9. [Packaging, isolation and installation](#9-packaging-isolation-and-installation)
10. [Client integration](#10-client-integration)
11. [Testing and verification](#11-testing-and-verification)
12. [Performance characteristics](#12-performance-characteristics)
13. [Security considerations](#13-security-considerations)
14. [Versioning and roadmap](#14-versioning-and-roadmap)
15. [Glossary](#15-glossary)

---

## 1. Purpose and scope

SDMX Arrow adds one media type, `application/vnd.apache.arrow.stream`, to the
Eurostat NSI Web Service (NSIWS). For a supported SDMX 2.1 time-series query
it writes the observations as an Apache Arrow IPC stream: one flat table with
a column per dimension, `OBS_VALUE` and the attributes.

Design goals, in priority order:

1. **Never wrong.** A response is either exactly the data the host retrieved,
   or it is visibly incomplete. Values are never rounded, codes never
   remapped, and unsupported shapes are refused rather than approximated.
2. **No change for existing users.** The stock host binaries, formats,
   query semantics and configuration stay as they are. Arrow is opt-in per
   request through the Accept header.
3. **Less work at both ends for large responses.** Binary columns instead of
   text, dictionaries instead of repeated codes, Zstandard-compressed batches.
4. **Readable by standard tools.** Any Arrow IPC reader can consume the
   stream; SDMX meaning travels in the schema metadata.

Version 0.1 serves one dataset per response, through either the SDMX 2.1 REST
API (`/rest/data`) or the SDMX 3.0 REST API (`/rest/v2/data`): time series and
structures without `TIME_PERIOD`, a single measure `OBS_VALUE`, and dataset,
group, series and observation attributes (up to 128). Everything the host does
not hand to plug-ins is refused before any data is sent (section 1). It targets
exact stock NSIWS 10.16.0 on .NET 10, on installations that serve only
published, public data (section 8).

The gate is structural, not tied to the API version: NSIWS sends both API
versions through the same format plug-in path, and the extension checks the
dataflow's DSD. A lab check (integration repository, branch `sdmx30-spike`,
run 50646912582, simple and rich fixtures, 250,000 rows each) found:

| SDMX 3.0 query | Arrow result |
|---|---|
| `/rest/v2/data/dataflow/{agency}/{id}/{version}/*` | 200, byte-identical to the 2.1 query for all profiles |
| `c[TIME_PERIOD]=ge:…+le:…` | 200, same rows and exact OBS_VALUE sum as the 2.1 `startPeriod`/`endPeriod` query and as SDMX-CSV |
| `attributes=none` | 200; attribute columns stay in the schema, with null values |
| `measures=none` | 200, empty table with the full schema (stock SDMX-CSV also returns no rows) |
| `dimensionAtObservation=AllDimensions` | 406 (refused, as designed); SDMX-CSV and SDMX-JSON 2.0 still answer |

The table above is the frozen release candidate. The `v0.1-parity` branch
widens the scope towards everything stock NSIWS serves for public data; each
item is listed with its lab evidence in `doc/release/arrow-v0.1/PARITY.md`.
Accepted there so far: dataset-level attributes, named groups whose records
precede the series, DSDs without `TIME_PERIOD` (served with `AllDimensions`),
and `dimensionAtObservation=AllDimensions` or another dimension for
time-bearing DSDs whose attributes are all observation-level.

Still out of scope: several measures (see 1.1), measures with an ID other
than `OBS_VALUE`, array values, measure dimensions, annotations, history and
as-of queries, multiple datasets, regrouped queries on DSDs with dataset,
group or series attributes, SOAP, and any deployment with rule-based
authorization, the policy module, embargoed or preview data.

### 1.1 Several measures: a limit of the host, not of Arrow

SDMX 3.0 allows a DSD with several measures. Arrow can carry them without
difficulty: one typed column per measure. The extension still refuses such
dataflows (406), because stock NSIWS 10.16 does not hand several measures to
a plug-in format. This was established in the lab with a fictional SDMX-ML
3.0 DSD with two measures (`OBS_VALUE` decimal, `OBS_COUNT` integer),
imported through the stock structure API and mapped with MAAPI (integration
repository, branch `v0.1-parity`, trace mode `measures`, runs 50663126302,
50663996361 and 50663906439).

**What the stock host does.** Its own SDMX 3.0 formats are correct:
SDMX-CSV 2.0, SDMX-JSON 2.0 and SDMX-ML 3.0 return both measures through both
REST APIs. SDMX-CSV 1.0 is refused with 422 on the 2.1 API; on the 3.0 API it
answers 200 with the `OBS_COUNT` column empty, and with `measures=OBS_COUNT`
it still writes `OBS_VALUE` and leaves `OBS_COUNT` empty.

**Why a plug-in gets only one value.** The host decides between SDMX 2.1 and
SDMX 3.0 data retrieval before any writer runs, from a fixed table of Accept
media types and versions (`AcceptHeaderToSdmxStandardMapper`, read in
`RetrieverManager.BuildDataResponse`). A plug-in media type is not in that
table, so retrieval is always SDMX 2.1: the writer receives one
`WriteObservation(time, value)` per observation, carrying the first measure,
and `WriteMeasureValue` is never called. Declaring an SDMX 3.0 data type on
the plug-in's format does not change this; it only removes the 422 on the 2.1
API. Accepting these dataflows would therefore repeat the SDMX-CSV 1.0 data
loss, which is why the extension refuses them.

**Array values behave the same way, and more dangerously.** For a DSD with
an array (multi-value) attribute, the stock host's SDMX 2.1 retrieval makes
no callback at all for that attribute, so a plug-in cannot tell that a value
is missing. The extension therefore refuses any DSD where a dimension,
attribute or measure has `maxOccurs` greater than one (trace mode `arrays`,
runs 50668149939 and 50668798551). With the host change below, a format
declaring SDMX 3.0 receives `WriteComplexAttributeValue` instead.

This matches the standard's own position: the SDMX 2.1 information model has
a single primary measure, and SDMX 2.1-era formats are not expected to carry
SDMX 3.0-only features. The stock SDMX-ML 2.1 formats refuse such dataflows
too. SDMX Arrow defines its parity with stock NSIWS within the SDMX 2.1-class
retrieval that the host gives plug-ins, and refuses SDMX 3.0-only features
before any data is sent, never with a partly empty table.

**The change that would remove the limit.** If the Accept table gives no
standard and the chosen format declares SDMX 3.0, the host should use SDMX 3.0
retrieval. In `DataRequestController.ParseRequest`, after the format is
resolved:

```csharp
if (dataRequest.SdmxStandard == SdmxStandard.Null &&
    restDataResponse?.Format?.SdmxDataFormat?.SchemaVersion?.EnumType == SdmxSchemaEnumType.VersionThree)
{
    dataRequest.SdmxStandard = SdmxStandard.VersionThree;
}
```

Built-in formats are unaffected, since their media types are in the table.
With this lab-only change (`benchmarks/arrow-trace/host-standard-proposal.patch`
in the integration repository) a format declaring SDMX 3.0 receives
`WriteObservation(time)` without a value followed by one `WriteMeasureValue`
per measure, through both APIs and with `AllDimensions`, and `measures=`
selects the measures correctly. The product does not ship or require this
change; it is documented here as a proposal for the host maintainers.

## 2. Architecture

```mermaid
flowchart LR
    C[Client<br>Accept: arrow] -->|HTTP| H[NSIWS 10.16 host]
    subgraph Host process
      H -->|plug-in discovery| B[Nsiws.Arrow.Bootstrap.dll<br>IsolatedArrowFormatFactory<br>IsolatedArrowWriterFactory]
      B -->|own AssemblyLoadContext| F[ArrowFormatFactory]
      F --> P[HostAccessPolicy]
      F --> L[LayoutResolver]
      F -. "lazy, dictionary profiles" .-> K[CodebookLoader]
      H -->|data retrieval callbacks| W[ArrowWriter]
      W --> E[ArrowEncoder<br>core, no host dependencies]
      E --> S[CompletionStream]
    end
    S -->|Arrow IPC stream| C
    H -.->|SQL| DB[(Dissemination DB)]
```

The host owns everything before the first byte of data: parsing the REST
query, mapping, SQL, dataflow permissions and HTTP. The extension owns only
the representation of the observations it is handed.

| Layer | Assembly | Depends on |
|---|---|---|
| Bootstrap | `Nsiws.Arrow.Bootstrap.dll` (in `Plugins/`) | host SDMX contracts only |
| Adapter | `Nsiws.Arrow.dll` (in `Plugins/Nsiws.Arrow.Private/`) | host SDMX contracts, core, ASP.NET Core configuration |
| Core | `Nsiws.Arrow.Core.dll` | Apache Arrow .NET 23, nothing from NSIWS or SDMXSource |
| Third-party | seven private DLLs: Apache.Arrow, Apache.Arrow.Compression, Apache.Arrow.Scalars, ZstdSharp.Port, K4os LZ4, LZ4 streams, xxHash | — |

The core can be tested, reused and reasoned about without a host. The adapter
is thin: it validates the order of host callbacks and turns them into rows.

## 3. Request lifecycle

```mermaid
sequenceDiagram
    participant C as Client
    participant H as NSIWS host
    participant F as ArrowFormatFactory
    participant W as ArrowWriter
    participant E as ArrowEncoder
    C->>H: GET /rest/data/{flow}/{key}<br>Accept: Arrow, profile sdmx-dict-zstd
    H->>F: GetDataFormats(request)
    F->>F: access policy allows? query and DSD in v1 scope?
    F-->>H: one lazy format per profile (or none → 406)
    H->>H: match Accept, resolve format (codelists loaded now)
    H->>W: GetDataWriterEngine(format, response stream)
    H->>W: StartDataset(dataflow, DSD)
    W->>E: Begin() → schema message
    loop each series
      H->>W: StartSeries, WriteSeriesKeyValue…, WriteAttributeValue (series)
      loop each observation
        H->>W: WriteObservation(period, value), WriteAttributeValue (observation)
        W->>E: AppendRow(previous row) → batch every 32,768 rows
      end
    end
    H->>W: Close()
    W->>E: Complete() → last batch + end-of-stream marker
    E-->>C: Arrow IPC stream
```

Notes:

- **Format offer.** `GetDataFormats` returns one response per profile, each
  advertised under its exact media type. Formats are `Lazy`: the codelists for
  dictionary profiles are read only if the host selects that profile.
- **One pending row.** An observation becomes a complete row only when the
  next observation, series or `Close` arrives, because its observation
  attributes follow it. `ArrowWriter.Commit` then hands the row to the encoder.
- **Series state.** Series dimensions and series attributes stay in the row
  buffer for every observation of the series; observation attributes are
  cleared for each observation, so a missing value is never carried over.
- **Batches.** The encoder writes a record batch every 32,768 rows, or earlier
  when the batch holds 16 million characters of plain text, and the last,
  shorter batch in `Complete`. The client can use each batch as it arrives.

## 4. Components

### 4.1 `ArrowFormatFactory` (adapter, `ArrowFormat.cs`)

Entry point discovered by the host as an `IDataWriterPluginContract`.

- Offers nothing when the access policy does not allow Arrow (section 8),
  so the host answers an Arrow-only request with its usual 406.
- Offers nothing for history or as-of queries, or a dimension at observation
  other than `TIME_PERIOD`.
- `detail=serieskeysonly` and `detail=nodata` give a complete stream without
  rows: the host sends series without observations, and a row is an
  observation. The host's SDMX-CSV has only its header line there.
- Uses `LayoutResolver` to check the DSD; offers nothing outside v1.
- Otherwise offers the five profiles. SOAP returns no format.

### 4.2 `LayoutResolver` and `Layout`

`LayoutResolver.TryCreate` derives the column layout from the dataflow and DSD
and returns null for any structure outside v1: groups, a primary measure other
than `OBS_VALUE`, extra measures, measure dimensions, fewer than 2 or more than
128 dimensions, not exactly one `TIME_PERIOD`, more than 128 attributes, an
attribute not attached at exactly one of series or observation level, or empty
or duplicate component ids.

`Layout` (core) re-checks the same invariants in its constructor and holds:
dataflow and DSD URNs, dimensions in DSD order, series dimensions, series and
observation attributes, all attributes in DSD order, and the set of coded
components.

### 4.3 `CodebookLoader` and `Codebook`

For dictionary profiles, `CodebookLoader` reads each coded, non-time component's
declared codelist through the request's retrieval manager. A codelist with 1 to
128 codes becomes a `Codebook`: the whole codelist ordered by ordinal code id,
with stable signed Int8 indices. Larger or empty codelists stay UTF-8. A missing
declared codelist or an empty code id fails the request. Every record batch
carries the identical, complete dictionary (Apache Arrow .NET 23 writes
dictionary batches once per stream). An observation code that is not in the
codelist of a dictionary-encoded column fails the stream.

### 4.4 `ArrowWriter` (adapter)

Implements the host's `IDataWriterEngine`. It maps callback ids to fixed row
slots once per request, enforces the callback order and refuses everything
outside v1: groups, complex attributes or measures, extra measures, annotations,
dataset attributes, repeated or misplaced attributes, duplicate or missing
series dimensions, a dataflow or DSD different from the resolved layout, more
than one dataset, and a non-empty footer (the host reporting an error). Every
refusal goes through one guard (`Require`) that aborts the encoder before
throwing. On success it logs `ARROW_EXTENSION rows=… batches=… profile=…`.

### 4.5 `ArrowEncoder` (core)

Builds the schema and metadata, one column builder per dimension and
attribute (plain UTF-8 or Int8 dictionary indices) and one for `OBS_VALUE`
(`decimal128(28,10)` or UTF-8). Rows are appended to builders and flushed as a
record batch at 32,768 rows. `Complete` writes the last batch and the
end-of-stream marker. Any failure calls `Abort`, which suppresses every further
write. The caller owns the transport stream.

### 4.6 `ArrowMeasure` (core)

Validates each `OBS_VALUE` once. Decimal profiles accept an optional sign,
ASCII digits and an optional decimal point, with at most 18 significant integer
digits and 10 fractional digits after removing insignificant zeros. Exponents,
separators, whitespace and non-finite tokens are refused, never rounded. Text
profiles keep the lexical value, including empty strings and exponent forms.

### 4.7 `CompletionStream` (core)

A write-only wrapper around the response stream. After `SuppressWrites`, every
write and flush is dropped. The Arrow library may write during disposal; this
wrapper guarantees that only an explicit, successful `Complete` can put the
end-of-stream marker on the wire. It never closes the host's stream.

### 4.8 `HostAccessPolicy` and `HostSettings` (adapter)

Decide once, at start-up, whether Arrow may be offered (section 8). Settings are
read the way the host reads them: ASP.NET Core defaults, every `config/*.json`,
environment variables, the command line, and legacy appSettings from the
`config/app.config` the host points `System.Configuration` at, including
`file` and `configSource`. Anything unexpected makes the settings unreadable,
which disables Arrow. The decision is logged as
`ARROW_EXTENSION access_policy=offered|not-offered reason=…`.

### 4.9 Bootstrap (`Nsiws.Arrow.Bootstrap.dll`)

The only assembly the host scans. It exposes `IsolatedArrowFormatFactory` and
`IsolatedArrowWriterFactory`, which lazily create the real factories from
`Nsiws.Arrow.dll` inside a private, non-collectible `AssemblyLoadContext`.
That context loads the Arrow libraries from `Plugins/Nsiws.Arrow.Private` and
defers everything else to the default context, so the SDMX contracts and the
.NET and ASP.NET Core frameworks are shared with the host and never duplicated.
Each private load is logged as `ARROW_EXTENSION private_load=…`.

## 5. Wire format

Summary of the [specification](spec/SDMX-ARROW-FLAT-V1.md):

| Part | Content |
|---|---|
| Container | Arrow IPC **stream** (not file, Parquet or Flight) |
| Columns, in order | every dimension in DSD order including `TIME_PERIOD` (non-nullable); `OBS_VALUE` (nullable); every attribute in DSD order (nullable) |
| Dimension and attribute types | UTF-8, or `dictionary<int8, utf8>` for codelists of 1–128 codes in the dictionary profiles; `dictionary<int8/int16/int32, utf8>` for up to 1,048,576 codes in the wide profiles |
| `TIME_PERIOD` | UTF-8, the SDMX lexical period; never converted to a date |
| `OBS_VALUE` | `decimal128(28,10)` (decimal profiles), `float64` (float64 profiles) or UTF-8 (text profiles) |
| Rows | one row per observation, in host order; series values repeated per row |
| Nulls | a missing attribute is null; an empty coded attribute becomes null; an empty non-coded attribute stays an empty string |
| Schema metadata | `sdmx.dataflow`, `sdmx.dsd` (URNs), `sdmx.layout` = `sdmx-flat-v1`, `sdmx.series_attributes`, `sdmx.observation_attributes` (JSON arrays), `sdmx.arrow.profile`; when used: `sdmx.dataset_attributes`, `sdmx.groups`, `sdmx.dimension_at_observation`, `sdmx.arrow.dictionary_policy` = `wide-v2` |
| Batches | up to 32,768 rows, fewer when the text is long (an implementation default, not a contract) |
| Completion | explicit end-of-stream marker `FF FF FF FF 00 00 00 00` only after success |

Labels and structure artefacts are not embedded; clients read them from the
structure API as usual. Dictionary indices have no meaning outside their
column's dictionary, and clients must not infer sort order from them.

## 6. Content negotiation and profiles

| Accept / Content-Type | OBS_VALUE | IPC compression | Dictionaries | Typical use |
|---|---|---|---|---|
| `application/vnd.apache.arrow.stream` | decimal128(28,10) | none | no | local, CPU-bound clients |
| `…;profile=sdmx-zstd` | decimal128(28,10) | Zstandard | no | |
| `…;profile=sdmx-dict-zstd` | decimal128(28,10) | Zstandard | yes | **default recommendation** |
| `…;profile=sdmx-text` | UTF-8 | none | no | values that fit neither decimal(28,10) nor float64 |
| `…;profile=sdmx-text-dict-zstd` | UTF-8 | Zstandard | yes | as above, compact |
| `…;profile=sdmx-wide-dict-zstd` | decimal128(28,10) | Zstandard | wide | large code lists (regions, products) |
| `…;profile=sdmx-text-wide-dict-zstd` | UTF-8 | Zstandard | wide | as above, published text |
| `…;profile=sdmx-float64` | float64 | none | no | services that store the measure as a double (up to 15 significant digits) |
| `…;profile=sdmx-float64-dict-zstd` | float64 | Zstandard | yes | as above, compact |
| `…;profile=sdmx-float64-wide-dict-zstd` | float64 | Zstandard | wide | as above, large code lists |

The plain type means the first row only. To the host it matches every row
equally, so `ArrowFormatFactory` then offers just that profile and any profile
the request names as well.

IPC compression is inside the stream and independent of HTTP
`Content-Encoding`. A request whose Accept header lists only Arrow types
receives Arrow or the host's 406; it never silently receives another format.
A dictionary-profile client must still accept plain UTF-8 columns, because
codelists above the profile's limit (128 codes, or 1,048,576 in the wide
profiles) fall back to UTF-8. The wide profiles return exactly the same rows as
their standard counterparts; only the dictionary index width changes
([wide-dictionary specification](spec/WIDE-DICTIONARY-V2.md)).

## 7. Failure semantics

| Situation | Behaviour | What the client sees |
|---|---|---|
| Host not qualified (section 8) | no Arrow format offered | 406 (or the host's earlier error) |
| Query or DSD outside v1 | no Arrow format offered | 406 |
| Unsupported callback (group, complex value, annotation…) | stream aborted | incomplete stream, no end-of-stream marker |
| `OBS_VALUE` not exactly representable in a decimal profile | stream aborted at that row | incomplete stream; use a text profile |
| Code not in the codelist of a dictionary column | stream aborted | incomplete stream |
| Missing declared codelist (dictionary profile) | format creation fails | host error response |
| Host reports an error footer, cancellation, disposal without `Close` | stream aborted | incomplete stream |
| Success | last batch + end-of-stream marker | complete stream |

HTTP headers, and often the status 200, are sent before the data is complete,
so **a client must check the end-of-stream marker**. pyarrow and other readers
may accept a stream that ends cleanly at a message boundary without the
marker; the examples in this repository check the last eight bytes explicitly.

## 8. Deployment gate

Arrow is disabled by default. The adapter decides once, at the first data
request after a start, and offers Arrow only if all of the following hold in the
effective host configuration:

| Setting | Where | Required value |
|---|---|---|
| `arrowExtension:publicDataOnly` | host JSON configuration or environment | `true` |
| `authorization:enabled` | `config/*.json` or environment, not `appsettings.json` | `false`, explicitly |
| `estat.sri.ws.policymodule` | `config/app.config` appSettings | `false`, explicitly |

Decision reasons, logged with the decision:

| Reason | Meaning |
|---|---|
| `confirmed-public-data-only` | Arrow offered |
| `host-settings-unreadable:<error>` | settings could not be read safely |
| `host-settings-unreadable:changed-since-start-restart-host` | a file differs from what the host was started with |
| `host-settings-unreadable:authorization-enabled-in-reloaded-file` | the flag stands in `appsettings.json`, which the host reloads |
| `authorization-enabled-missing` / `-unparsable` | rule authorization flag absent or invalid |
| `policy-module-missing` / `-unparsable` | policy module flag absent or invalid |
| `rule-authorization`, `policy-module` | an access control is enabled |
| `public-data-confirmation-required` | the operator has not confirmed public data |

The confirmation is an operator statement that every mapped observation and
structure, **including unused codes that v1 dictionaries carry**, is already
published. It is not a security classifier. The legacy authentication module
alone does not change the decision. There is no override in v1. Never disable
an existing access control to make Arrow available. Restart after changes; the
decision is not reloaded.

## 9. Packaging, isolation and installation

The release package for each platform contains the bootstrap, the private
directory with `Nsiws.Arrow.dll`, `Nsiws.Arrow.Core.dll` and the seven
third-party DLLs, license notices and a manifest. `extensions/arrow/overlay.py`
builds and installs it:

- `build` derives the private dependency closure from the publish's
  `deps.json`, refuses native or runtime-specific assets and any SDMX assembly
  (those must be shared with the host), and records SHA-256 digests of the
  stock baseline and the payload.
- `install` verifies the stock runtime against the recorded baseline (every
  binary, by digest; for the 22 compiled from the NSIWS source also by a
  fingerprint of names, references, constants and code, so that another build
  of the same source is accepted) and refuses anything else, verifies every payload digest,
  then copies the stock runtime to a new, separate directory and adds the
  overlay there, using an atomic rename. The stock directory is never modified.
- Rollback is switching the service back to the untouched stock directory.
  The database and its configuration are never changed by the extension.

Accepted platforms for the candidate: Linux (disposable lab), Windows Server
2025 with IIS in-process and SQL Server 2022 LocalDB, and Kubernetes (kind,
service port-forward, not ingress). See the
[acceptance record](release/arrow-v0.1/ACCEPTANCE-2026-12-20.md).

## 10. Client integration

| Client | Read | Notes |
|---|---|---|
| Python, pyarrow | `pa.ipc.open_stream(body).read_all()` | decimals exact |
| pandas | `table.to_pandas(types_mapper=pd.ArrowDtype)` | the default conversion creates Python `Decimal` objects and is several times slower |
| polars | `pl.from_arrow(table)` | dictionaries become categoricals |
| DuckDB | `duckdb.sql("SELECT … FROM table")` on the Arrow table, or `INSERT … SELECT` | decimals exact |
| PostgreSQL | ADBC `adbc_ingest` (binary COPY) | types carried over |
| R | `arrow::read_ipc_stream(raw_body)` | decimals become doubles; dictionaries become factors |
| JavaScript | `apache-arrow` `tableFromIPC`, with a Zstandard codec registered | v1 uses Int8 dictionaries. A decimal comes without its scale and without an error (1.255 as 12550000000, seen with 21.2.0): use `value.valueOf(type.scale)` or a float64 profile |

Checklist for client code:

1. Send an Arrow-only Accept header with the profile; check the response
   Content-Type.
2. Check the last eight bytes for the end-of-stream marker before using the data.
3. Treat `TIME_PERIOD` as text; parse it according to the frequency.
4. Accept both dictionary and plain UTF-8 columns.
5. Read structure (labels, codelists) from the structure API as before.

Runnable examples: [`examples/`](../examples/README.md).

## 11. Testing and verification

| Layer | What is tested | Where |
|---|---|---|
| Core | independent dependency graph, immutable layout, round trips, batch boundaries, abort without end-of-stream | `extensions/arrow/core/tests` |
| Adapter | lexical round trip, late decimal failure, abandoned stream, unknown code, byte parity between adapter and core, callback guards, access policy decisions and host setting sources | `extensions/arrow/tests` |
| Packaging | private closure of seven DLLs, nine notice texts, offline installer and rollback checks | source CI |
| Non-behavioral changes | base and head built without debug symbols; assemblies must be byte-identical | development repository |
| Examples | Python and R readers on a sample stream; truncated stream refused | `examples-check.yml` |
| Host acceptance | install, standard format parity, all profiles, guard modes returning 406, rollback, on Linux, IIS and Kubernetes | integration repository |
| Callback traces | stock host callback order and stock CSV/JSON oracle for dataset, group, annotation, no-time, several-measure and array fixtures; product rows compared on both REST APIs | `arrow-trace-lab.yml` |
| Frozen wire digests | ten SHA-256 values of the standard profiles, both REST APIs; wide profiles compared row by row | every integration run |
| Release matrix | 5 sizes × 4 formats × 3 runs, every response verified against the fixture | integration repository |
| Research scenarios | Python and R clients, database loading, browser viewer, bulk Parquet | integration repository |

Every performance or acceptance number counts only if its answer matches the
synthetic fixture: row counts and an exact decimal sum.

## 12. Performance characteristics

> Measured in December 2026 with 0.1.0, against JSON. Against SDMX-CSV we saw no
> general advantage in response time; the newer numbers, with their limits, are in
> the [README](../README.md#why).

Measured on 2-vCPU GitHub runners with a fictional dataflow of 10,000 series
(re-acceptance run 50673935036, median of 3); see the measurement report for
method and full tables. Absolute times depend on the runner; the ratios were
the same in the earlier acceptance (1.59×, −43%).

| 2 million observations | SDMX-JSON 1.0 + gzip | Arrow, dictionary + Zstd |
|---|---:|---:|
| Ready for use | 15.4 s | 9.9 s (1.56× sooner) |
| Server CPU | 16.7 s | 9.6 s (−43%) |
| Bytes | 15.9 MB | 11.5 MB |
| Client decode | 1.74 s | 0.08 s |

Wide dictionaries: with a 5,000-code dimension (400,000 rows) the stream takes
1.18 MB instead of 2.24 MB; on the live service a 140-code area column took
1.43 MB instead of 2.08 MB.

Where the gain comes from: no number formatting or parsing (binary decimals),
codes written once per stream (dictionaries) and no per-row text structure.
Where it does not help: small responses, where query time and the fixed cost of
a schema dominate (at 4 observations the Arrow stream is larger than gzipped
JSON); and links so slow that bytes dominate, where gzip-compressed text of
similar size performs similarly. Sampled server memory stayed between 255 and
289 MB for every size and format, because rows are streamed in bounded batches
rather than built up in memory.

## 13. Security considerations

- **Public data only.** v1 is qualified only where every mapped observation and
  structure is already public. Rule authorization, the policy module, embargo,
  previews and per-user views are not qualified, and the gate refuses them.
- **Dictionaries reveal codelists.** A v1 dictionary carries the whole codelist,
  including codes absent from the response. This is harmless for public
  codelists and the reason restricted deployments are excluded.
- **No new endpoints, credentials or network access.** The extension reads no
  secrets, opens no connections and adds no routes; it writes only to the
  response stream it is given. No cross-request codelist cache is kept.
- **Fail closed.** Unreadable or unexpected configuration disables Arrow;
  invalid data stops the stream without an end-of-stream marker.
- **Host advisories.** The stock NSIWS 10.16.0 baseline has known dependency
  advisories that this extension does not fix. No production-security claim is
  made.
- **Untrusted input in clients.** Arrow readers should apply their usual limits
  to streams from untrusted sources; the browser experiments were run on
  trusted fixtures only.

## 14. Versioning and roadmap

- **Contract stability.** A published Accept value and profile never change
  meaning. New behaviour gets a new, separately negotiated profile and a new
  `sdmx.layout` or policy metadata value.
- **Wide dictionaries** are part of 0.1 as two separately negotiated profiles;
  the standard profiles are unchanged byte for byte.
- **Considered:** a compact numeric profile (decimal64) only with proven
  consumer support; SDMX 3.0 several measures as one column each once the
  host delivers them (section 1.1) and array values as Arrow list columns;
  qualified support for access-controlled hosts; the same column layout on disk as Parquet for bulk downloads.

## 15. Glossary

| Term | Meaning |
|---|---|
| Arrow IPC stream | Apache Arrow's streaming message format: schema, optional dictionaries, record batches, end-of-stream marker |
| Record batch | a block of rows stored column by column |
| Dictionary encoding | each distinct code stored once; rows hold small integer indices |
| End-of-stream marker | the eight bytes `FF FF FF FF 00 00 00 00` that close a successful stream |
| Profile | one of the five v1 combinations of value type, compression and dictionaries |
| NSIWS | the Eurostat NSI Web Service, part of the SDMX Reference Infrastructure (SDMX-RI) |
| Fixture | the fictional dataflow used in all tests and measurements |
