# Changelog

## 0.1.2 — January 2027

Profiles, columns, types and values are unchanged, except that a missing value
now arrives as a null. Accepted on Linux and Kubernetes; **not run on Windows
or IIS** ([acceptance record](doc/release/arrow-v0.1/ACCEPTANCE-0.1.2-2026-12-31.md)).

Security fix: the access gate now compares the setting files with what the host
was started with. The gate decides at the first data request and read only the
files. If an operator switched the policy module or rule authorization off in a
file while the host was running, and nobody had asked for data since the start,
Arrow was offered although that control still ran.

- What it could show: the codes of the codelists a dataflow uses, which the
  dictionary profiles carry, to a reader whom the host refuses the codelists.
  The host checks every request before Arrow is reached, so data it refuses
  stayed refused, and Arrow got the same rows as SDMX-CSV.
- It takes a change by the operator, on a host whose operator has also
  confirmed that everything is public. A reader cannot cause it.
- Affected versions: 0.1.0 and 0.1.1. Restarting the host after a change, as
  the documentation asks, avoids it.
- `authorization:enabled` from an `appsettings.json` file keeps Arrow closed:
  the host reloads that file while it runs. State it in `config/*.json` or in
  the environment.

Hardening, found by a security scan before the release:

- A record batch also ends when it holds 16 million characters of text. A long
  note on a dataset or a series stands on every row, and a batch of 32,768 rows
  took 2.9 GB with eight notes of 4,000 characters, now 0.27 GB. Ordinary
  streams keep their bytes.
- The installer checks the finished copy again, takes setuid and setgid bits
  off its files, refuses Windows junctions as it does symbolic links, and
  reminds you to set the rights of the copy. A host file whose sections are
  laid out unusually is no longer taken for a rebuild.

Fix: a dataflow with a missing value, a database null in the measure column,
stopped the stream in the decimal and float64 profiles, the plain type
included. NSIWS hands such a value over as an empty text, which is not a
number. It is now a null `OBS_VALUE`. The text profiles are unchanged: they
carry the empty text. Affected versions: 0.1.0 and 0.1.1; a way around is
`;profile=sdmx-text`.

Fix: a dataflow without a time dimension stopped the stream in every profile
when an attribute depended on some of the dimensions. NSIWS sends such an
attribute after each observation there. Affected versions: 0.1.0 and 0.1.1; a
way around is `detail=dataonly`.

When a stream is stopped, the host's log now names the first reason. Before,
it said only `Incomplete/error stream.`

Fix: a request for `application/vnd.apache.arrow.stream` without a profile
could be answered with `profile=sdmx-zstd`, a Zstandard-compressed stream,
where the documentation promises an uncompressed one. The `Content-Type` named
the profile that was sent, and the values were right.

- Cause: to the host, a type without a profile matches every profile equally.
  It takes the first of equal matches, and which one is first depends on the
  order in which the file system lists the plug-in DLLs. The same package could
  therefore answer differently on two servers.
- Such a request is now offered the uncompressed decimal profile only, and any
  profile it names beside the plain type. All other requests are unchanged.
- On an affected server this answer becomes larger: 493 KB instead of 168 KB
  for 5,000 fictional observations. Columns, types and values are the same, and
  a reader that opened the compressed stream opens this one. A client that
  wants compression names it, for example `;profile=sdmx-dict-zstd`.
- Without the update, `;profile=none` gives the uncompressed stream on every
  server. Affected versions: 0.1.0 and 0.1.1.

Fix: the installer accepts a stock NSIWS 10.16.0 that was compiled elsewhere.
The packages of 0.1.0 and 0.1.1 compared every file by hash, but 22 of the 402
files are compiled from the NSIWS source and differ in every build, so those
packages fit only the machine they were made on.

- For these files the package now also holds a fingerprint of the content:
  names, references, constants, resources and the code of every method. Only
  what a build leaves behind is ignored (source folder, commit, time, module
  id). NuGet libraries must still be the exact files.
- Another version, an added or missing library and a changed line of code are
  refused as before, and the message names the files.
- `overlay.py build --rebuild` adds the fingerprints of the same source built
  by another .NET SDK.

Fix: a value written with zeros beyond the tenth decimal, such as
`1.500000000000` from a decimal(38,12) column, stopped the stream in the
decimal profiles although decimal128(28,10) holds it exactly. It is now sent.
Values that would need rounding are refused as before.

## 0.1.1 — December 2026

Fix: services that store the measure as a double publish values with up to
15 significant digits (for example `12.3456789012345`). The decimal profiles
cannot hold them exactly, so for such dataflows every numeric profile failed
the stream and only the text profiles worked.

- Three float64 profiles: `sdmx-float64`, `sdmx-float64-dict-zstd` and
  `sdmx-float64-wide-dict-zstd`. A value is accepted only when the float64
  denotes exactly the published number; every value of at most 15 significant
  digits does. `NaN` is kept; infinities are refused. Nothing is rounded.
- The existing seven profiles, their names, ordinals and output are unchanged;
  the new profiles are appended and negotiated explicitly.
- The decimal profiles' refusal message names the float64 and text profiles.
- Accepted again on Linux, Kubernetes and Windows IIS with the float64
  profiles included ([acceptance record](doc/release/arrow-v0.1/ACCEPTANCE-0.1.1-2026-12-24.md)).

## 0.1.0 — December 2026

First public version. Independent experimental work for exact stock
NSI Web Service 10.16.0 on .NET 10.

- Apache Arrow IPC stream output for SDMX data queries:
  `application/vnd.apache.arrow.stream`, opt-in per request; existing
  formats are unchanged.
- SDMX 2.1 REST API (`/rest/data`) and SDMX 3.0 REST API (`/rest/v2/data`);
  the same structures give the same stream on both.
- Time series and structures without `TIME_PERIOD`; dataset, group, series
  and observation attributes (up to 128); `dimensionAtObservation`.
- Seven profiles: exact decimals (decimal128(28,10)) or published text,
  optional Zstandard compression, dictionaries for code lists of up to 128
  codes, and wide dictionaries for up to 1,048,576 codes.
- Streaming in record batches of up to 32,768 rows; a response is complete
  only with the explicit Arrow end-of-stream marker.
- Structures the host does not hand to plug-ins (SDMX 3.0 several measures
  and array values, measure dimensions, history and as-of queries, several
  datasets per response) are refused before any data is sent.
- Public-data-only start-up gate: Arrow is offered only after explicit
  operator confirmation, with rule authorization and the policy module off.
- Side-by-side installer and rollback for Linux, Windows IIS and Kubernetes;
  the stock service, database and configuration are not changed.
- Measurement report (English and Turkish) with method and raw synthetic
  results.
