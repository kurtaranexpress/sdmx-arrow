<h1 align="center">SDMX Arrow</h1>

<p align="center">
  <b>Apache Arrow output for the Eurostat NSI Web Service</b><br>
  Large SDMX responses as typed columns that a program reads without parsing text.
</p>

<p align="center">
  <img alt="status: experimental, v0.1" src="https://img.shields.io/badge/status-experimental%2C%20v0.1-orange">
  <img alt="NSIWS 10.16" src="https://img.shields.io/badge/NSIWS-10.16-blue">
  <img alt=".NET 10" src="https://img.shields.io/badge/.NET-10-512bd4">
  <img alt="Apache Arrow IPC" src="https://img.shields.io/badge/Apache%20Arrow-IPC%20stream-0f6fb3">
  <img alt="licence EUPL-1.1" src="https://img.shields.io/badge/licence-EUPL--1.1-lightgrey">
</p>

In our trial with 2 million observations, turning the received data into a table
was about 10 times faster with Arrow than with CSV, and the server worked less.
In response time and in size we saw no general advantage: the size depends on
the compression. The numbers and their limits are under [Why](#why).

SDMX Arrow is a plug-in for the NSI Web Service that answers one more media
type, `application/vnd.apache.arrow.stream`. It uses the host's own query,
mapping and data-retrieval path, so nothing changes for existing users and
formats. Clients that ask for Arrow get the observations as an Arrow IPC stream
that pandas, polars, DuckDB, R and SQL engines read directly. JavaScript reads
it too, but its Arrow library does not apply the scale of a decimal: 1.255
arrives as 12550000000 without an error. In JavaScript ask for
`;profile=sdmx-float64`, or read each value with `value.valueOf(type.scale)`.

> **Independent experimental work, version 0.1.**
> Target: exact stock NSIWS 10.16.0 on .NET 10. Not an official Eurostat or
> SDMX product; no production support. Version 0.1 is for installations that
> serve only published, public data. See [safety and scope](#scope-of-version-01-public-data-only).

> **Number limit: if you do not know your data, start with `;profile=sdmx-text`**
> (or `;profile=sdmx-text-wide-dict-zstd`, compressed). The type without a profile,
> `sdmx-zstd`, `sdmx-dict-zstd` and `sdmx-wide-dict-zstd` send the measure as a
> decimal with at most 18 digits before and 10 after the point. They never round:
> at the first value that does not fit, the stream stops. The client then sees
> status 200 and, on many servers, a broken connection. **On IIS the answer looks
> finished** (tried on Windows Server 2025 over HTTP/1.1), so always check the
> [end marker](#quick-start-for-data-users). Do not use the rows that
> arrived before the stop; ask again with a text profile. Among nine public dataflows of the OECD
> and the IMF that we sent through the encoder, six had such a value; the
> compressed text profile carried all nine. More under [profiles](#supported-scope-version-01).

## What is Apache Arrow?

[Apache Arrow](https://arrow.apache.org/) is an open standard for tables: typed
columns (exact decimals, text, coded values) laid out so that a program can use
them without parsing. Its IPC stream format sends such a table over the network
in batches. pandas, polars, DuckDB, R, Spark and most data tools read it
natively. Parquet is its sibling for files: an Arrow response becomes a Parquet
file in one line (`pyarrow.parquet.write_table(table, "data.parquet")`).

SDMX-JSON and SDMX-CSV are text: the server writes every code and number as
characters, and the client parses them back. Arrow skips both steps.

## Why

What we measured, 1 January 2027: the released 0.1.2 on a stock NSIWS 10.16.0,
2 million fictional observations, one machine with service, database and client.

| 2 million observations | SDMX-CSV | SDMX-CSV, gzip | SDMX-JSON, gzip | Arrow, dictionary + Zstd |
|---|---:|---:|---:|---:|
| Size | 177.5 MB | 19.3 MB | 15.9 MB | 11.5 MB |
| CPU of service and database | 16.9 s | 17.6 s | 22.9 s | 13.2 s |
| Response time, median of 10 | 6.9 s | 7.8 s | 13.4 s | 9.4 s |
| From memory to an Arrow table, median of 5 | 745 ms | 1,024 ms | not measured | 76 ms |

- **Reading: about 10 times faster than CSV** (76 against 745 ms). This is one
  step only, from the response in memory to a table, with `pyarrow.csv` as the
  CSV reader, on one core. It is not the time of the whole request. The two
  tables differ a little: Arrow brings its types and codes, the CSV reader
  guesses the types.
- **Size: it depends on the compression.** With Zstd, Arrow is about 40% smaller
  than CSV with the gzip of NSIWS itself, which is a fast and weak one. In a
  second trial ordinary gzip (level 6) brought the same CSV down to 9.4 MB,
  less than Arrow with Zstd (12.9 MB there). On five public dataflows of the
  OECD and the IMF the two were about equal in three, and CSV with gzip was
  much smaller in the two with long texts. Without compression Arrow is larger
  than CSV (196 against 177.5 MB). NSIWS does not compress Arrow itself: ask
  for a profile with `zstd`.
- **Less work for the server:** the Arrow profiles took 18 to 34% less CPU than
  CSV, the database included.
- **Response time: no general advantage.** Arrow was faster than JSON and not
  faster than CSV. The same profile took 8 s in one round and 11 s in another,
  so differences under 2 s mean nothing.
- **Small queries do not benefit.** At 50,000 observations Arrow and JSON with
  gzip have the same size and take about the same time.
- **Numbers are never rounded.** A value that does not fit the profile stops the
  stream; see the number limit above.

Not measured: a slow network, real data through a real service, a database on
another machine. The [measurement report of 0.1.0](https://github.com/kurtaranexpress/sdmx-arrow/releases/download/v0.1.0/SDMX-Arrow-0.1.0-report.pdf)
([Türkçe](https://github.com/kurtaranexpress/sdmx-arrow/releases/download/v0.1.0/SDMX-Arrow-0.1.0-rapor-tr.pdf))
of December 2026 compares with JSON on other machines and also covers loading
into databases and a browser. Its "1.6 times sooner" is against JSON with gzip.

## Quick start for data users

Ask the usual SDMX REST data URL for Arrow with one header:

```
Accept: application/vnd.apache.arrow.stream;profile=sdmx-dict-zstd
```

**Python**

```python
import pyarrow as pa, requests

accept = "application/vnd.apache.arrow.stream;profile=sdmx-dict-zstd"
body = requests.get(url, headers={"Accept": accept}).content
assert body.endswith(b"\xff\xff\xff\xff\x00\x00\x00\x00"), "incomplete response"
table = pa.ipc.open_stream(body).read_all()        # then .to_pandas(), polars, DuckDB ...
```

**R**

```r
accept <- "application/vnd.apache.arrow.stream;profile=sdmx-dict-zstd"
resp   <- httr2::req_perform(httr2::req_headers(httr2::request(url), Accept = accept))
table  <- arrow::read_ipc_stream(httr2::resp_body_raw(resp))
```

A response is complete only if it ends with the Arrow end-of-stream marker;
never use one that does not. If it stops, a value may be beyond the
[number limit](#supported-scope-version-01): ask with `;profile=sdmx-text`.
Tested examples for pyarrow, pandas, polars, DuckDB and R, with a fictional
sample stream for trying them offline, are in [`examples`](examples/README.md).
If the server does not offer Arrow for a query, it answers with its usual 406.

## Try it on an existing NSIWS

SDMX Arrow is installed as a separate copy next to your running service. The
stock service, its database and its configuration are not changed, so going
back means starting the stock service again.

1. **Check the scope.** Version 0.1 is only for installations that serve
   published, public data ([why](#scope-of-version-01-public-data-only)).
2. **Download the package** and `overlay.py` from the
   [Releases page](../../releases) and check their SHA-256. There is one package
   for all platforms. 0.1.2 was accepted on Linux and Kubernetes, and
   on 1 January 2027 tried on Windows Server 2025 with IIS.
3. **Make the copy.** Stop the stock service, then:

   ```sh
   python3 overlay.py install /path/to/stock sdmx-arrow-0.1.2-nsiws-10.16.0.zip /path/to/arrow-copy
   ```

   The installer never writes into the stock directory. It accepts stock
   NSIWS 10.16.0, also when you compiled it yourself on Linux, and refuses any other
   version and any host whose code was changed. **Known fault of 0.1.2:** it also
   refuses a service compiled on Windows (`2 different: NSIWebServiceCore.deps.json,
   NSIWebServiceCore.dll`). The same source compiled on Linux is accepted and runs
   on Windows with IIS. This will be corrected in the next version.
4. **Confirm public data** in the copy's configuration, for example in a
   separate `config/arrow-public-data.json`:

   ```json
   { "arrowExtension": { "publicDataOnly": true } }
   ```

   `authorization:enabled` and `estat.sri.ws.policymodule` must already be
   `false`, and `authorization:enabled` must stand in `config/*.json` or the
   environment, not in `appsettings.json`. Do not switch off an access control
   to make Arrow work.
5. **Start the copy** and ask a known query with
   `Accept: application/vnd.apache.arrow.stream;profile=sdmx-dict-zstd`. After
   the first data request the log says `ARROW_EXTENSION access_policy=offered`,
   or why not.
   All other formats answer exactly as before.
6. **Roll back** by stopping the copy and starting the stock service. There is
   nothing to undo in the database.

Details and platform notes: [installation and rollback guide](doc/release/arrow-v0.1/INSTALL-ROLLBACK.md).

## Supported scope (version 0.1)

SDMX Arrow serves, as Arrow, what stock NSIWS 10.16 serves for published data
through the retrieval it gives plug-in formats. Everything else is refused
before any data is sent, never answered with a partly empty table. Evidence
for each line: [the parity checklist](doc/release/arrow-v0.1/PARITY.md).

| Supported | Refused (406, or the stream fails closed) |
|---|---|
| SDMX 2.1 REST API (`/rest/data`) and SDMX 3.0 REST API (`/rest/v2/data`), one dataset per response | Several datasets in one response |
| Time series, and DSDs without TIME_PERIOD (served with `AllDimensions`) | |
| `dimensionAtObservation` TIME_PERIOD, `AllDimensions` or another dimension (for DSDs whose attributes are all observation-level) | Regrouped queries on DSDs with dataset, group or series attributes |
| Dataset, named group, series and observation attributes, up to 128 | Data annotations; other group callback shapes |
| One measure, `OBS_VALUE` | SDMX 3.0 several measures and array values: the stock host does not hand them to plug-ins ([why](doc/TECHNICAL.md#11-several-measures-a-limit-of-the-host-not-of-arrow)); measure dimensions; another measure ID |
| Ordinary data queries | History and as-of queries |
| Installations that serve only published, public data | Hosts with rule authorization, the policy module, or unconfirmed scope |

Profiles (`application/vnd.apache.arrow.stream` with an optional `profile` parameter):

| Profile parameter | OBS_VALUE | IPC compression | Coded columns |
|---|---|---|---|
| (none) | decimal128(28,10) | none | UTF-8 |
| `sdmx-zstd` | decimal128(28,10) | Zstandard | UTF-8 |
| `sdmx-dict-zstd` | decimal128(28,10) | Zstandard | dictionary, codelists of 1 to 128 codes |
| `sdmx-text` | UTF-8 (published text) | none | UTF-8 |
| `sdmx-text-dict-zstd` | UTF-8 (published text) | Zstandard | dictionary, 1 to 128 codes |
| `sdmx-wide-dict-zstd` | decimal128(28,10) | Zstandard | dictionary, up to 1,048,576 codes (Int8/Int16/Int32 indices) |
| `sdmx-text-wide-dict-zstd` | UTF-8 (published text) | Zstandard | dictionary, up to 1,048,576 codes |
| `sdmx-float64` | float64 | none | UTF-8 |
| `sdmx-float64-dict-zstd` | float64 | Zstandard | dictionary, 1 to 128 codes |
| `sdmx-float64-wide-dict-zstd` | float64 | Zstandard | dictionary, up to 1,048,576 codes |

Through the SDMX 3.0 API the same structures give the same stream: the
unfiltered fixtures returned byte-identical Arrow responses for every profile
on both APIs. Equivalent period-filtered responses may differ in order (stock
CSV too). The wide profiles return exactly the same rows as their 128-code
counterparts; only codelists over 128 codes change from text to a dictionary
(lab: a 140-code area column, 250,000 rows, 2.08 MB → 1.43 MB).

Values that do not fit decimal(28,10) are refused by the decimal profiles,
never rounded. Many services store the measure as a double and publish up to
15 significant digits (for example `12.3456789012345`); such values need the
float64 profiles, which accept a value only when the float64 denotes exactly
the published number. The text profiles keep the published value as sent. In the 128-code
profiles, larger codelists are sent as text.
The [draft flat v1 wire specification](doc/spec/SDMX-ARROW-FLAT-V1.md) is
the normative description.

## How it works

1. `ArrowFormatFactory`, an NSIWS data-writer plug-in, offers one Arrow
   format per profile for a supported request; the host matches them
   against the Accept header like any other format.
2. `ArrowWriter` receives the host's normal writer callbacks and flattens
   series and observations into rows. Retrieval, mapping and dataflow
   permissions stay with the host.
3. `ArrowEncoder` (in `core`, with no host dependencies) builds the Arrow
   schema, dictionaries and record batches of 32,768 rows, and writes the
   end-of-stream marker only after a fully successful response.
4. The bootstrap loads the extension and its Arrow libraries in their own
   assembly-load context, side by side with the unmodified host.

## Scope of version 0.1: public data only

Version 0.1 is disabled by default. The operator must expressly confirm that
**all mapped data and structural metadata (including every unused codelist
code) are already published and public** by setting
`arrowExtension:publicDataOnly=true` in the pinned host JSON configuration.
In addition, both `authorization.enabled=false` and
`estat.sri.ws.policymodule=false` must be set explicitly. If either access
control is active, its flag is absent/invalid, the configuration cannot be
read, or the public-data confirmation is absent/false, no Arrow formats
are offered. An otherwise permitted Arrow-only request is normally rejected
by the host with 406; earlier host auth/errors retain their own status.
There is no override for access-controlled hosts in v0.1.

**Do not disable existing access controls to install Arrow.** Use a separate,
already-public test deployment; never point it at protected or unreleased
data, private structures, preview stores or user-specific views. The
confirmation is an operator assertion, not a security classifier. Legacy
authentication alone does not establish whether data is public. The normal
host retrieval and login flow remains unchanged. Restart the host after
configuration changes; the access decision is not hot-reloaded.

Role, embargo, structural-confidentiality and cache isolation are not qualified
for protected data. Version 0.1 dictionaries include unused codes. No
production support or publication permission is implied.

Installation and rollback steps are in the
[installation guide](doc/release/arrow-v0.1/INSTALL-ROLLBACK.md).

## Documentation

| | |
|---|---|
| [Technical documentation](doc/TECHNICAL.md) | Architecture, request flow, components, failure semantics, deployment gate, testing, security |
| [Wire specification](doc/spec/SDMX-ARROW-FLAT-V1.md) | Schema, values, dictionaries, streaming and errors (draft, normative) |
| [Installation and rollback](doc/release/arrow-v0.1/INSTALL-ROLLBACK.md) | Side-by-side install, public-data confirmation, rollback |
| [Acceptance record](doc/release/arrow-v0.1/ACCEPTANCE-2026-12-20.md) | Linux, IIS and Kubernetes acceptance, guard scenarios, release matrix |
| [Re-acceptance after parity](doc/release/arrow-v0.1/REACCEPTANCE-PARITY-2026-12-20.md) | Same matrix on the parity code, wide dictionaries, unchanged speed and CPU ratios |
| [0.1.1 acceptance](doc/release/arrow-v0.1/ACCEPTANCE-0.1.1-2026-12-24.md) | Float64 profiles; Linux, Kubernetes and IIS accepted again |
| [0.1.2 acceptance](doc/release/arrow-v0.1/ACCEPTANCE-0.1.2-2026-12-31.md) | Fixes and the access gate; Linux and Kubernetes; Windows and IIS not run |
| [Examples](examples/README.md) | Python and R readers, fictional sample stream |
| [Measurement report](../../releases) | PDF on the Releases page: method, every measurement, use cases |
| [Changelog](CHANGELOG.md) | What changed in each version |
| [Security](SECURITY.md) | Supported versions, how to report a problem |
| [Contributing](CONTRIBUTING.md) | Scope, build, style, data rules |
| [Licensing](ARROW-LICENSING.md) | EUPL-1.1 and third-party notices |

## Repository layout

| Path | Content |
|---|---|
| `extensions/arrow/core` | Host-independent Arrow encoder: schema, dictionaries, batches |
| `extensions/arrow` | NSIWS adapter (`ArrowFormatFactory`, `ArrowWriter`), access policy, installer |
| `extensions/arrow/bootstrap` | Loads the extension in its own assembly-load context |
| `extensions/arrow/tests`, `extensions/arrow/core/tests` | Executable tests |
| `examples` | Python and R examples |
| `doc` | Specification, release records, measurement report |

## Build and test (source only)

Requires the .NET 10 SDK and Python 3.10 or newer. No full NSIWS checkout,
database, credentials, or institutional data is necessary for these
standalone tests.

```sh
dotnet restore extensions/arrow/core/tests/Nsiws.Arrow.Core.Tests.csproj
dotnet run --project extensions/arrow/core/tests/Nsiws.Arrow.Core.Tests.csproj -c Release --no-restore
dotnet restore extensions/arrow/tests/Nsiws.Arrow.Tests.csproj
dotnet run --project extensions/arrow/tests/Nsiws.Arrow.Tests.csproj -c Release --no-restore
dotnet publish extensions/arrow/Nsiws.Arrow.csproj -c Release -o artifacts/arrow
dotnet build extensions/arrow/bootstrap/Nsiws.Arrow.Bootstrap.csproj -c Release -o artifacts/bootstrap
python3 benchmarks/arrow-extension/test_overlay.py
python3 doc/release/arrow-v0.1/verify_offline.py
```

These tests establish source build and offline behavior only. Real host,
IIS, Kubernetes, role and publication/security acceptance run separately
against the pinned host baseline. An independent build is not a certified
or distributable overlay by itself.

Formatting follows `.editorconfig` (`dotnet format whitespace --folder
extensions/arrow --verify-no-changes`). See [Contributing](CONTRIBUTING.md).

## Release status

Version 0.1.2, January 2027. The first version was accepted against exact stock NSIWS 10.16.0 on
Linux, Windows Server 2025 with IIS (SQL Server 2022) and Kubernetes, then
re-accepted on the final code
([acceptance](doc/release/arrow-v0.1/ACCEPTANCE-2026-12-20.md),
[re-acceptance](doc/release/arrow-v0.1/REACCEPTANCE-PARITY-2026-12-20.md)).
0.1.2 was accepted on Linux and Kubernetes only
([record](doc/release/arrow-v0.1/ACCEPTANCE-0.1.2-2026-12-31.md)).
Packages and their SHA-256 checksums are on the
[Releases page](../../releases); changes are listed in the
[changelog](CHANGELOG.md).

Protected data, roles, embargo, previews, structural confidentiality and
user-specific cache isolation are out of scope. The stock host has known
upstream dependency advisories (10 packages, two with High findings); Arrow
does not fix them. This is experimental compatibility, not production support.
To report a security problem, see [SECURITY.md](SECURITY.md).
