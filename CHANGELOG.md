# Changelog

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
