# 0.1.2 acceptance — 2026-12-31

> **Windows and IIS were not run with 0.1.2.** IIS was last accepted with
> 0.1.1. Fictional fixtures only.

0.1.2 is a fix release; the changelog lists the fixes. Names and columns of
all ten profiles are unchanged, and so are the values, except that a database
null, which stopped a numeric stream before, is now a null.

## What was run

The steps of the 0.1.1 acceptance, extracted from its workflow and run on one
local Linux machine instead of a hosted runner, with the sources of commit
`9ef6cfa` and a stock NSIWS 10.16.0 built there from the same source revision.

| Part | Result |
|---|---|
| Linux, simple fixture: 50,000 rows for each profile tried, SDMX 3.0 routes, wide dictionaries, stock-candidate-stock rollback, three closed access modes | PASS |
| Linux, rich fixture: the same with 250,000 rows, and the load test | PASS |
| Linux, 2,000,000 rows: 60 measured answers from 4 to 2,000,000 rows, every one verified | PASS |
| Kubernetes, local kind cluster, node v1.31.12: install, 50,000 verified rows, rollback | PASS |
| Core tests 6, host adapter tests 15, installer tests 22, offline check | PASS |
| Plug-in order: Arrow loaded first and last, three queries (5,000 rows on the 2.1 and 3.0 routes, 50,000 rows): the plain type is uncompressed in both, the nine named profiles are byte-identical to 0.1.1 | PASS |
| Windows Server, IIS | **NOT RUN**, needs a Windows machine |
| NSIWS 8.15 | Refused, as intended: the installer stops (`runtime binary inventory differs`), `build` answers `Wrong NSIWS version`, nothing is written. The plug-in is for 10.16.0 only |

## Local differences from the hosted runs

- The kernel has no IPv6, so the lines that block IPv6 egress were left out.
- kind ran with `restrict_oom_score_adj`, because the container may not lower
  that value, and with node image v1.31.12.
- Images were loaded from the local Docker, not pulled inside the cluster.

## Scope of the evidence

- Commit names are of the development repository. The first four rows are of
  `9ef6cfa`, which has the access gate fix and the hardening below. After it
  only the installer changed (it refuses an unusual section layout); the simple
  fixture and Kubernetes were run again with that change (`472a739`): PASS.
  The release differs from `472a739` in documents only. The comparison of the
  plug-in orders was made with `9e9944a`; after it the adapter changed for
  a database null, for flows without a time dimension and in the access gate.
- Four more cases on a real NSIWS 10.16.0, 14 queries each, equal to the
  service's SDMX-CSV: 50,000 rows with 10,000 nulls in a decimal and in a float
  column; no time dimension; a decimal(28,12) column.
- The installer check was also run apart: builds from another folder and with
  SDK 10.0.200, 10.0.300 and 10.0.405 accepted; 10.0.100 only with
  `--rebuild`; one changed source line refused; a package installed on another
  build answered 2,000,000 rows. A Windows build and Eurostat's own binaries
  were not tried.
- Everything else is as in the [0.1.1 acceptance](ACCEPTANCE-0.1.1-2026-12-24.md).

## Access gate and security scan, 31 December

- **Access gate.** On a running NSIWS 10.16.0, eleven cases: open; policy module
  switched on and off with a restart; policy module, rule authorization (in
  `config/*.json` and in `appsettings.json`) and the confirmation changed in the
  files after the start and before the first data request; both controls
  switched on after the start. 0.1.1 offered Arrow in four of them although a
  control still ran or the confirmation was missing at the start; 0.1.2
  offers it in none. SDMX-CSV was answered in every case, and data the host
  closed to anonymous readers stayed 403 in every format.
- **Scan.** A scan of `extensions/arrow` by Claude Security (a model's reading
  with independent verification, no proof of absence) reported three findings,
  none high: memory with long uncoded attribute text, and two about the
  installer run by a privileged account. All three are changed in 0.1.2,
  each with a test that failed before. Windows behaviour (junctions, access
  lists) was not run: there is no Windows machine.
