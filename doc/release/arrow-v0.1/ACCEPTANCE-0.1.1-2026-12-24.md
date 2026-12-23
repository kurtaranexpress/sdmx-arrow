# 0.1.1 acceptance — 2026-12-24

> Run numbers refer to the private lab repository. Fictional fixtures only.

0.1.1 is a fix release. The problem was found with a published dataflow from
a production NSIWS: its measure is stored as a double and published with up
to 15 significant digits, which decimal128(28,10) cannot hold, so every
numeric profile failed that stream. 0.1.1 adds three float64 profiles; the
seven 0.1.0 profiles are unchanged.

## What was run

The same acceptance as 0.1.0 on exact stock NSIWS 10.16.0 / .NET 10, with the
0.1.1 core sources (public commit `9bcc641`), plus the float64 profiles in the
Linux fixture verifier.

| Platform | Run | Result |
|---|---|---|
| Linux, simple fixture (SQL Server 2022, isolated network) | 51435200154 | PASS; every profile including `sdmx-float64` and `sdmx-float64-dict-zstd`, 50,000 rows each, every value checked exactly |
| Linux, rich fixture | 51435200154 | PASS; same, 250,000 rows each |
| Kubernetes (local images, Service port-forward) | 51435200154 | PASS; rollback and verified stream |
| Windows Server 2025, in-process IIS, SQL Server 2022 LocalDB | 51435200267 | PASS |
| Core and host tests (float64 exact values, exponent notation, NaN, nulls, refusals, decimal contract unchanged) | both runs | PASS |

The packages in the release are the exact overlays built and accepted in
these runs (collected by the private release-assets run of the same branch;
SHA-256 in `SHA256SUMS`).

## Scope of the evidence

- The lab fixtures store the measure as `decimal(18,4)`; through the stock
  host they show that the float64 profiles are offered, negotiated and encoded
  exactly. Values with 15 significant digits are covered by the core tests
  (synthetic values) and were checked end to end outside this repository.
- Everything else is as in the [0.1.0 acceptance](ACCEPTANCE-2026-12-20.md):
  public-data-only installations, no production support, previous stock
  dependency warnings remain.
