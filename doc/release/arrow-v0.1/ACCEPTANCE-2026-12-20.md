# v0.1 public-only acceptance — 2026-12-20

> Run numbers refer to the private lab repository; the raw synthetic results are in [evidence](evidence/).

**Private release preparation. Not a release, tag, production certification or
publication approval.** Keep this repository private until the owner expressly
approves external distribution. Lite is a separate prototype; v0.2 wide
dictionaries are a separate core experiment and are not part of v0.1.

## Exact scope and decision

The owner elected to restrict v0.1 to already published public data. The
hardened guard requires explicit public-only confirmation and both host rule
authorization and legacy policy module explicitly disabled. Missing, malformed
and unreadable settings disable Arrow; no access-control override exists.
Do not turn off an existing control to install. The operator assertion is not
proof of publication status. Eligible dictionaries include unused code IDs.
Role/embargo/preview/private metadata and user-specific caching are not qualified.
Experimental exact stock NSIWS 10.16.0 / .NET 10 compatibility; previous stock
dependency warnings remain (including High); no production support. No
institutional data, production credentials or internal service addresses used.

## Source and live evidence

- Hardened independent code: f5b3fbe1124ba439a62380a4dcee47a3aac25f57,
  independent CI 50620270191 (success).
- Integration acceptance: 75bff74cd7823076b5b78025a2877ed44276a70c.
  All 20 extension source files match the independent source by Git blob SHA.
- Corresponding source CI/archive: d8320e0877299e8c0b1da8bf8333db97b77d771f,
  independent CI 50621494405 (success), artifact 17363957116. The downloaded
  archive digest and Git commit comment were verified.
- Linux and Kubernetes CI 50620463806
  passed all jobs (simple, rich, scale). IIS CI
  50620463847
  passed actual Windows Server 2025 in-process IIS / SQL Server 2022 LocalDB.

| Guard mode (fictional Linux fixture) | Arrow formats | Standard formats |
| --- | --- | --- |
| Confirmed public-only; both controls disabled | All five successful, explicit EOS | Stock JSON/CSV/XML equal |
| Rule authorization enabled | 5/5 HTTP 406 | JSON/CSV/XML equal stock |
| Policy module enabled | 5/5 HTTP 406 | JSON/CSV/XML equal stock |
| Public-only confirmation false | 5/5 HTTP 406 | JSON/CSV/XML equal stock |

Earlier override flag deliberately present in all three closed modes; no
override works. Closed modes tested with the permitted lab importer identity.
Anonymous/invalid credentials keep normal stock denials on the public fixture.
Missing/invalid settings covered by source tests; not an exhaustive ACL or PIT
test. Previous stock scoped role diagnostics are unresolved and not passed.

Linux stock -> candidate -> stock rollback and stock byte identity passed;
rich fixture all five profiles independently verified at 250,000 rows,
simple fixture likewise. IIS tested all five profiles on four-observation
probe and stock restoration (LocalDB, not remote SQL Server). Kubernetes tested
isolated local images, Service port-forward (not ingress), rollback and verified
50,000 rows in two batches with explicit EOS: first decoded batch 818 ms,
complete verified response 1,232 ms. Do not infer production-network timings.

## Repeated performance measurements

[Raw synthetic release matrix](evidence/guarded-release-matrix.json): 60 captured
responses and 39,600,048 observations verified; 5 sizes, 4 format/encoding tuples,
3 warm repetitions per point. Buffered client; verification outside timing.
Same runner, fictional DSD and mapping, not a production or DataBrowser test.

2,000,000 observations, same-run medians:

| Metric | JSON 1.0 + gzip | Dict + Zstd Arrow |
| --- | ---: | ---: |
| HTTP response complete | 9.483 s | 6.803 s |
| Client ready | 10.919 s | 6.864 s |
| Server CPU | 11.950 s | 6.850 s |
| Transferred bytes | 15,856,740 | 11,534,664 |
| Client decode/analytic processing | 1,388.738 ms | 58.246 ms |
| Sampled peak RSS | 281,100 KiB | 284,168 KiB |

Ready time down 37.1%, server CPU down 42.7%, bytes down 27.3%; client
processing about 23.8x faster. RSS is about 1.1% higher, not zero increase.
Four-observation requests favor JSON; do not claim a universal crossover.
Prior 50594531008 matrix is a separate measurement with different runner
timings, not proof that the guard improved performance.

## Exact package preservation and next checkpoint

Linux rich artifact 17364430502, inner overlay SHA-256:
190c90e8828eb2c3bc5cf557bb368958aff96d9cf8ef6ddd1110b2fb671edee4.
Download verified against actual NuGet cache inventory: 7 third-party DLLs
from 7 packages, 3 original DLLs; 9 notice hashes verified, Arrow advisory
report clean. Installer equals independent source. Private outer Linux bundle
with matching CI source ZIP, installer, notices and provenance generated and
verified (not a release).

The initial Kubernetes/IIS workflows preserved evidence, not the exact ZIPs.
The workflow-only retention changes did not alter any of the 20 extension
source files. Kubernetes/Linux 50621653213
at 0c1089dc7ddc88f8801ee446885e5c37c98af0d0 passed.
The exact Kubernetes-tested ZIP (artifact 17364781453) SHA-256 is
2f3a660144bc5f25342d4003e9b1f61a4860d5a764f82b2365f469371c6603aa,
matching the independently recorded [acceptance](evidence/guarded-kubernetes-acceptance.json)
and [dependency provenance](evidence/guarded-kubernetes-provenance.json).
The private Kubernetes outer bundle uses that exact Linux overlay; it is
identified as linux in package metadata with the Kubernetes acceptance run.
Its SHA-256 is f195b851d22e619cedaa1affedc81dd7a5ad47955d578fd86a03a2ebfb6503fd.
The repeated stream check verified 50,000 observations in two batches,
first decoded batch 1,479 ms and complete verification 2,171 ms, showing
runner-to-runner variability relative to the original run. Both passed.

Windows IIS runs 50621653235 and 50622556080 passed actual product/rollback
and matched seven third-party DLLs but failed the notice byte check on a
Windows working copy / git archive (text conversion).
The raw-Git-blob workflow-only fix d4b2068d5b68490ac8ba3c6ea30bcc12f096a274
preflights all nine notice SHA-256 values before building. The final
actual IIS run 50634122872
passed every step: stock -> five-profile candidate -> stock, exact tested
overlay digest, seven DLL source-package matches, all nine notice hashes.
Exact artifact 17369249241, evidence 17369464220. The downloaded tested
inner overlay SHA-256 is
f2f0a504628a93c5b65036d87bdde87b69eb53c51708c3c0e4ac13fd3e6721d4;
it matches [IIS acceptance](evidence/guarded-iis-acceptance.json) and
[build provenance](evidence/guarded-iis-provenance.json).
All ten payload digests, package inventory, and notices were checked again
on download. The Windows checkout installer differs from Git bytes only
by CRLF conversion; the outer bundle contains the canonical source.
Private Windows outer bundle SHA-256:
4a80a80a5c466bca85ac7eab99b656bf4cf74bfe6e76466c1febd28e9669c28b.
Each private platform bundle uses the validated source snapshot d8320e...
(same 20 source files; older documentation); prepare matching final
clean public source and release packages only after review/approval.
Linux, Kubernetes and IIS exact private platform packages are now prepared.
Updated private source CI 50635887560 completed successfully on
ad0e7176a1f90717f1faac79c2cf135c15a7e164, artifact 17369703841; source
archive SHA verified, all 20 implementation files identical to d8320e.
This subsequent doc-only record adds the paired results.

## Guard cost: same-run paired comparison

A separate synthetic performance experiment completed successfully in private CI
50634581183.
The old adapter is built from c885decdcbd2b2bb757feb40c165c170348a10b0.
The harness verifies the only changed packaged DLL is the adapter; stock
host, core, bootstrap, private third-party packages and configuration are
identical. Both variants are confined to the fictional public-data CI lab;
the historical adapter is never a distribution artifact. Four balanced
paired blocks (AB BA BA AB) verify 50k and 2M observations per variant,
with fresh host and a 250k warmup per block. The run verified 16 measured responses (16,400,000 observations), plus
eight warmups (2,000,000 observations); every measured stream of a given
size was byte-identical across variants. Artifact 17370041626 was retrieved
and the summary independently recalculated from the eight pair records.
See [paired raw data](evidence/guard-ab-pairs.json),
[summary](evidence/guard-ab-summary.json), and
[exact adapter-only provenance](evidence/guard-ab-provenance.json).

| Size / metric | Before median | Guarded median | Median paired change |
| --- | ---: | ---: | ---: |
| 50k HTTP complete | 3,938.88 ms | 3,919.87 ms | -0.20% |
| 50k server CPU | 2,130 ms | 2,120 ms | +0.23% |
| 2M HTTP complete | 13,840.70 ms | 13,716.11 ms | -0.71% |
| 2M client ready | 13,948.61 ms | 13,834.88 ms | -0.63% |
| 2M server CPU | 14,735 ms | 14,705 ms | +0.07% |

The individual 2M HTTP paired deltas ranged from -3.44% to +0.88%, and
CPU from -3.40% to +1.30%. Four paired repetitions cannot establish exact
equivalence, but they show no detectable material guard slowdown in this
synthetic test; do not claim a speedup or compare absolute times with the
separate release matrix. Guard remains mandatory.

## Report and publication decisions

Report review branch report-v0.1-review updates the server matrix and corrects
RSS, SQL latency and protected authorization claims. The owner approved
Cüneyt Kurt as author and an independent personal experimental scope, not
institutional endorsement. Updated report author/cover CI 50635070091,
private artifact 17369123466: 11 A4 pages; cover was visually rechecked,
pages 2-11 identical in text and rendered pixels to the prior review.
GitHub profile is the contact. The public repository is a clean snapshot of
the private development history.
