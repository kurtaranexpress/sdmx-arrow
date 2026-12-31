# SDMX Arrow flat time-series profile — v1 draft

Status: independent experimental project specification, draft for the v0.1
release candidate. Not an official SDMX standard or a production certification.
This document describes the implemented v1 wire contract, with explicit
acceptance requirements and unproven areas. It is not a declaration that
every listed conformance check has passed. The parity branch adds dataset
attributes and named groups; acceptance status is tracked separately in
`doc/release/arrow-v0.1/PARITY.md`.

## 1. Scope and negotiation

The wire representation is an Apache Arrow IPC **stream**, not an Arrow
file, Parquet, Arrow Flight, JSON, or JSON converted on a client. The
supported subset is one SDMX 2.1 time-series dataset with a single primary
measure named OBS_VALUE and TIME_PERIOD at observation level. Two to 128
dimensions, and zero to 128 attributes, are supported subject to the
restrictions below. There must be exactly one TIME_PERIOD dimension.

For an explicitly enabled, already-public deployment (section 6), an Arrow-only
Accept request selects one of the following v1 representations. Existing NSIWS
formats and query semantics are untouched.

| Accept / Content-Type | OBS_VALUE Arrow type | IPC compression | Dictionary policy |
|---|---|---|---|
| application/vnd.apache.arrow.stream | decimal128(28,10) | none | none |
| application/vnd.apache.arrow.stream;profile=sdmx-zstd | decimal128(28,10) | Zstandard | none |
| application/vnd.apache.arrow.stream;profile=sdmx-dict-zstd | decimal128(28,10) | Zstandard | v1 dictionary |
| application/vnd.apache.arrow.stream;profile=sdmx-text | UTF-8 | none | none |
| application/vnd.apache.arrow.stream;profile=sdmx-text-dict-zstd | UTF-8 | Zstandard | v1 dictionary |
| application/vnd.apache.arrow.stream;profile=sdmx-wide-dict-zstd | decimal128(28,10) | Zstandard | wide dictionary ([WIDE-DICTIONARY-V2](WIDE-DICTIONARY-V2.md)) |
| application/vnd.apache.arrow.stream;profile=sdmx-text-wide-dict-zstd | UTF-8 | Zstandard | wide dictionary ([WIDE-DICTIONARY-V2](WIDE-DICTIONARY-V2.md)) |
| application/vnd.apache.arrow.stream;profile=sdmx-float64 | float64 | none | none |
| application/vnd.apache.arrow.stream;profile=sdmx-float64-dict-zstd | float64 | Zstandard | v1 dictionary |
| application/vnd.apache.arrow.stream;profile=sdmx-float64-wide-dict-zstd | float64 | Zstandard | wide dictionary ([WIDE-DICTIONARY-V2](WIDE-DICTIONARY-V2.md)) |

Measure values are never rounded. A decimal profile accepts a published value
only when decimal128(28,10) holds it exactly. A float64 profile accepts a
published value only when the float64 it parses to denotes the same decimal
number: the shortest round-trip spelling of that double, read as a decimal,
equals the published value. Every value of at most 15 significant digits
passes, which covers hosts that store the measure as a double; `NaN` is sent as
NaN; infinities are refused. Any other value fails the stream (no
end-of-stream marker), and the client may retry with a text profile.

The profile parameter is project-specific and experimental. IPC buffer
compression is separate from HTTP Content-Encoding. A text-profile client
must not assume a numeric column. A dictionary-profile client must also
handle UTF-8 fields (including coded fields with large codelists).
No Arrow representation is offered for unsupported query/layout shapes.
An explicit Arrow-only request must not silently receive a different
successful format. An unsupported response need not have an Arrow body.

The adapter excludes history/as-of queries, multiple datasets, non-TIME_PERIOD
observation dimensions, multiple measures/measure dimensions, complex
attributes or measures, and data annotations. Groups whose keys cannot be
resolved against the series dimensions are refused; a group arriving after
a series is a stream failure, not a silently ignored callback.
Explicitly unsupported callbacks and incomplete/error footers fail closed.
This initial profile is not general SDMX 2.1 or SDMX 3.x coverage. The
structural gate does not depend on the REST API version: a supported DSD
gives the same stream through the SDMX 2.1 and the SDMX 3.0 REST API.

## 2. Schema and rows

The schema contains, in order:

1. All DSD dimensions in DSD order, including TIME_PERIOD in its declared
   position; non-nullable UTF-8 or eligible dictionary-encoded UTF-8.
2. OBS_VALUE (nullable), as declared in the negotiation table.
3. All supported dataset, group, series and observation attributes in DSD attribute order,
   nullable UTF-8 or eligible dictionary-encoded UTF-8.

Each row represents one observation accepted by the host data writer.
Dataset attributes are repeated across the single dataset's rows. Group
attributes are repeated only in rows whose series key matches the declared
group key (each group dimension, exact code, ordinal equality); unmatched
groups or missing values produce null for that group's attributes. Series
dimensions and series attributes are repeated in each affected row. The
producer retains group records before series streaming, not observations;
group IDs, keys and attribute scopes must be declared, unique and complete.
An ambiguous duplicate group instance is a stream failure.
Observation attributes are scoped to that observation; a missing value is
not carried over from a prior row or prior series. Dimension values and
TIME_PERIOD must be non-empty strings. TIME_PERIOD is the SDMX lexical
period; no conversion to Arrow date/time is implied. The writer preserves
host observation order, and does not perform independent filtering, sorting,
deduplication or aggregation. Clients must not infer sort order from a
dictionary or an IPC batch.

All field IDs must be unique, non-empty and exact case-sensitive component
IDs; OBS_VALUE is reserved for the measure. Each attribute belongs to
exactly one dataset, named group, series or observation attachment scope.
Schema metadata:

| Key | Value |
|---|---|
| sdmx.dataflow | Full dataflow URN |
| sdmx.dsd | Full DSD URN |
| sdmx.layout | sdmx-flat-v1 |
| sdmx.series_attributes | JSON array of series attribute IDs |
| sdmx.observation_attributes | JSON array of observation attribute IDs |
| sdmx.arrow.profile | Decimal, Zstd, DictionaryZstd, Text, or TextDictionaryZstd |
| sdmx.dataset_attributes | Optional JSON array of dataset attribute IDs (omitted when empty) |
| sdmx.groups | Optional JSON array of objects with `id`, `dimensions` (group key IDs), and `attributes` (attached attribute IDs), in declared group order (omitted when empty) |

These are Arrow schema metadata strings, not additional columns. The two
optional keys are omitted on all original v1 layouts; no field order or
metadata value changes for those layouts. Labels,
complete structure artefacts and SDMX dataset/header semantics are not
embedded or implied. Request appropriate authorized structure metadata
separately where required.

## 3. Values and nulls

Decimal profiles represent a number exactly as Arrow Decimal128 precision
28, scale 10 (up to 18 integer digits and 10 fractional digits after ignoring
insignificant leading integer and trailing fractional zeros). The producer
accepts an optional sign, ASCII decimal digits and an optional decimal point
with at least one digit. No exponent, grouping separator, whitespace,
non-finite token, or silently rounded value is allowed. A lexical spelling
may change in a decimal representation; its numeric value must not.
A null measure remains null; an empty non-null lexical measure is not a
valid decimal. A producer must reject a non-representable value instead of
coercing it to zero, null, double or rounded decimal. The NSIWS plug-in
receives a database null as an empty text and hands it on as a null measure
in the decimal and float64 profiles; the text profiles keep the empty text.

Text profiles preserve the original non-null lexical measure, including
empty strings, exponent tokens and non-numeric text; null is distinct.
Missing attributes are null. Empty coded attributes are normalized to null;
empty non-coded attributes remain empty strings. Coded values are not labels.

## 4. v1 dictionary policy

For dictionary profiles, the NSIWS adapter reads each coded non-time
component's declared codelist through the request retrieval manager. A
non-empty codelist containing 1 through 128 codes is eligible for a stable,
unordered Arrow dictionary with signed Int8 indices (0 through 127) and
UTF-8 values. The adapter orders the entire codelist by ordinal code ID.
Indices have no SDMX meaning independent of their field's dictionary.
A missing declared codelist or empty/duplicate eligible code ID must not be
silently substituted. An observation containing an unknown code for a
dictionary-encoded field fails the stream.

A codelist with more than 128 codes, or an empty codelist, uses ordinary UTF-8
in v1; TIME_PERIOD always uses UTF-8. No code is truncated, remapped or
replaced with an index when UTF-8 fallback is used. Non-dictionary fields do
not independently validate every observed code against a codelist; the
normal data retrieval and host semantics still apply.

The complete eligible codelist (including unused codes) is materialized in
the stream dictionary. The dictionary must stay stable across record batches;
no reindexing, replacement or request-dependent hidden change within a
stream. This includes codes not present in the requested observations. The operator must
confirm that all mapped data and metadata, including these unused codes, are
already public. Version 0.1 is not a confidentiality or entitlement classifier.
Equal observation rows alone do not prove confidentiality.

## 5. Streaming and errors

The v0.1 implementation targets bounded record batches of 32,768 rows;
a final batch may contain fewer rows. Batch size is an implementation
default, not a fixed consumer contract. The stream contains a schema,
any required dictionaries and record batches, then explicit Arrow IPC
end-of-stream (EOS) marker FF FF FF FF 00 00 00 00 after successful completion.

A consumer may decode and show a provisional first batch while subsequent
batches are still arriving. It must not declare a complete result solely
from HTTP 200, a Content-Type, or an early decoded batch. Require successful
HTTP framing, successful decoding and explicit EOS. Cancellation, incomplete
HTTP, late validation failure, or disposal without a successful Close must
not be treated as a complete successful result. After HTTP headers have
been sent, the producer may be unable to change the status; incomplete
stream detection is therefore necessary. The writer does not own or close
the host transport.

## 6. Deployment gate and release criteria

Version 0.1 of the plug-in is disabled by default. On the pinned host the adapter offers no Arrow
formats unless the effective configuration explicitly declares all three:

- `arrowExtension:publicDataOnly=true` in host JSON configuration;
- `authorization:enabled=false` in JSON configuration;
- `estat.sri.ws.policymodule=false` in `config/app.config` appSettings.

Both controls must be explicitly disabled, settings readable, and the public-only
confirmation true. Missing, invalid, or unreadable settings must disable Arrow.
There is no access-control override in v0.1. On a disabled host an otherwise
permitted Arrow-only request is expected to receive the normal host 406;
earlier authentication and request errors retain normal host behavior. Legacy
authentication alone does not establish whether data are public.

Only a separate already-public deployment is supported. Never disable existing
access controls to install the extension, and never point it at protected or
unreleased observations, private structures, preview stores or per-user views.
The confirmation is an operator assertion, not a check of publication rules.
Restart the host after any configuration changes; the decision is made once, at the first
data request, and a file changed since the start keeps Arrow closed.
No protected-data role, embargo, grant/revoke, or cross-user cache isolation is
qualified. The v1 adapter introduces no cross-request codelist cache.

Acceptance compares stock and candidate standard formats on the same fictional
published flow and requires semantically equal observations, checks anonymous and
invalid credentials, and verifies that active rule authorization, active policy,
and missing/false confirmation hide all five Arrow representations. A stock error
is a diagnostic, not proof of successful authorization or guard conformance.

Release evidence must include independently decoded Arrow rows, semantic
comparison with JSON and regression checks for stock formats, EOS/late
error tests, provenance and installation/rollback on the declared
platforms. Experimental compatibility with stock 10.16.0 does not imply
that its dependency advisories have been resolved or production support.

## 7. Wide dictionaries (implemented as separate profiles)

The wide policy is now implemented as the two separately negotiated profiles
above and is specified in [WIDE-DICTIONARY-V2.md](WIDE-DICTIONARY-V2.md); the
v1 dictionary policy in section 4 is unchanged. The text below is the original
design note.

### Original design note

A proposed wide-dictionary profile should be explicitly negotiated and
versioned; it must not silently change the existing v1 profiles. Use signed
Int8 for 1..128 codes, Int16 for 129..32768, and Int32 from 32769 subject to
explicit memory/cardinality bounds (do not attempt to allocate the
theoretical entire index domain). Preserve ordinal code order, UTF-8
fallback or an explicit refusal for out-of-budget codelists, null/empty
semantics, exact measures and stable dictionary batches. Consider whether
full dictionaries are visible to the authenticated user before encoding;
a broader cache is a separate security design.

Test 0, 1, 128, 129, 32768, 32769 and over-budget cardinalities, unknown
codes, empty/duplicate codes, mixed encoded/plain fields, null/empty
attributes, multiple batches, incomplete HTTP/IPC, and independent
roundtrips with supported Python/.NET/JavaScript consumers. Benchmark
compressed byte size, CPU and memory for large and sparse codelists,
including codelists with many unused codes. Retain v1 compatibility.

Do not assume scaled Int64 values are general Decimal values. Potential
decimal64 or other numeric profile changes require a separately negotiated
contract and proven independent consumer support. Profile consolidation
and tuning should not retroactively break a published Accept value.

