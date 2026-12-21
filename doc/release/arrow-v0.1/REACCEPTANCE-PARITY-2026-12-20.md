# Re-acceptance after the parity work (2026-12-20)

> Run numbers refer to the private lab repository; the raw synthetic results are in [evidence](evidence/).

Code: `v0.1-parity` (parity scope, array-component refusal, wide-dictionary
profiles). Integration repository runs; fictional data only.

| Check | Run | Result |
|---|---|---|
| Linux matrix: simple, rich, 2M-row scale with release benchmark; Kubernetes; concurrent load and client disconnects; live DataBrowser | 50673935036 | all jobs green |
| Windows IIS acceptance | 50673876225 | green |
| Public-data guard A/B (2M scale) | 50676162477 | green |
| Callback traces, six modes (dataset, group, annotation, no-time, several measures, arrays) | 50672292763 | green |
| Frozen v1 wire digests (10, both REST APIs) and wide-dictionary live probe | 50672292750 | green |
| Standalone source tests incl. wide widths and shared-core byte parity | sdmx-arrow 50672266568 | green |

## Performance, 2,000,000 observations (median of 3)

| | SDMX-JSON 1.0 + gzip | Arrow `sdmx-dict-zstd` | Previous acceptance |
|---|---|---|---|
| Client ready | 15.40 s | 9.87 s (1.56× faster) | 1.59× (50620463806) |
| Server CPU | 16.72 s | 9.58 s (−43%) | −43% |
| Bytes | 15.86 MB | 11.53 MB | identical |
| Client decode | 1,735 ms | 85 ms | 1,389 vs 58 ms |

The runner was slower than in the earlier acceptance for both formats; the
ratios are unchanged, so the parity changes add no measurable server cost.

## Wide dictionaries

- Lab benchmark, 400,000 rows, 5,000-code list: `sdmx-dict-zstd` 2,241,704 B,
  `sdmx-wide-dict-zstd` 1,184,848 B (−47%); encode time 330–726 ms vs
  317–432 ms over three rounds.
- Live service, simple fixture, 140-code area column, 250,000 rows: 2.08 MB →
  1.43 MB (−31%), identical rows on both APIs; rich fixture (no list over 128
  codes) unchanged.
