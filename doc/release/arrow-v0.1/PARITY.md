# Parity with stock NSIWS 10.16 (v0.1 release criterion)

> Run numbers refer to the private lab repository; the raw synthetic results are in [evidence](evidence/).

**Rule.** Whatever stock NSIWS 10.16.0 serves as SDMX-CSV or SDMX-JSON for
published, public data, SDMX Arrow serves as Arrow. The one deliberate
exception is access-controlled data (rule authorization, policy module,
embargoed or preview data): that is a separate, security-first line of work.

**Measure of done.** Every refusal below is closed, or listed under
"Deliberately excluded" with the reason. A refusal is closed only when a lab
acceptance scenario shows the Arrow rows match stock SDMX-CSV for the same
query (row count, every column, exact values) and the v1 profiles for
already-supported structures stay byte-identical.

Status on 2026-12-20, from the code on `v0.1-release-candidate`
(`ArrowFormat.cs`, `ArrowWriter.cs`) and the SDMX 3.0 API spike (run
50646912582).

## Already at parity

| Area | Evidence |
|---|---|
| SDMX 2.1 REST API, single OBS_VALUE time series, series and observation attributes | acceptance runs on `arrow-v0.1-acceptance` |
| SDMX 3.0 REST API (`/rest/v2/data`) for the same structures, `c[...]` filters, `attributes=none` | spike run 50646912582; five full unfiltered-profile SHA matches in runs 50653263260 and 50653507788; filtered query semantic equivalence, not always identical order |
| Values outside decimal(28,10) | text profiles carry the published value |

## Refusals to close

### Request level (`ArrowFormat.cs`, format not offered, client gets 406)

| # | Refusal | Stock NSIWS | Work |
|---|---|---|---|
| R1 | `dimensionAtObservation` other than TIME_PERIOD, incl. `AllDimensions` | serves | Flat rows already carry every dimension; accept, handle the host's observation-concept callbacks, verify order and rows |
| R2 | `includeHistory` | serves | Record what the host sends for each version (lab trace), then add the version columns |
| R3 | `asOf` | serves | As R2 |

### Structure level (`Layout.TryCreate`, whole dataflow refused)

| # | Refusal | Stock NSIWS | Work |
|---|---|---|---|
| S1 | DSD declares any group (even if unused) | serves | **Named groups implemented and accepted** (50655463520); group attributes matched to declared series-key dimensions. Verify remaining dimension-only/implicit group and combined real-host shapes. |
| S2 | Dataset-level attributes | serves | **Accepted** (50655463520); one constant column each, optional `sdmx.dataset_attributes` metadata. |
| S3 | Primary measure with an ID other than OBS_VALUE | serves | Use the DSD's measure IDs as column names |
| S4 | Several measures (SDMX 3.0) | serves in its SDMX 3.0 formats only; SDMX-ML 2.1 and CSV 1.0 (2.1 API) refuse | **Refused by design (406).** The host serves plug-ins as SDMX 2.1-class formats; several measures are an SDMX 3.0-only feature. Same outcome as the stock 2.1 formats, without CSV 1.0's silent empty column. Host proposal documented (TECHNICAL 1.1). |
| S5 | Measure dimension (SDMX 2.1) | serves | Keep as an ordinary coded dimension column (as CSV does) |
| S6 | No TIME_PERIOD dimension | serves | Same flat layout without a time column |
| S7 | More than 128 dimensions or attributes | serves | Lift the cap; check schema and dictionary limits |

### Writer level (`ArrowWriter.cs`, stream fails closed mid-response)

| # | Callback refused | Work |
|---|---|---|
| W1 | Annotations on dataset, series, observation | Dataset annotations in schema metadata; series and observation annotations as one nullable JSON column, or a documented drop if stock CSV drops them too |
| W2 | `StartGroup`, `WriteGroupKeyValue` | **Accepted for named, complete groups before series**; late/ambiguous groups fail closed. See S1. |
| W3 | `WriteAttributeValue` outside a series | **Accepted** for declared dataset and named group attributes before series; wrong scopes fail closed. |
| W4 | `WriteMeasureValue` | See S4: the stock host never calls it for a plug-in format |
| W5 | `WriteComplexMeasureValue`, `WriteComplexAttributeValue` (SDMX 3.0 arrays) | **Refused by design (406), gate fixed.** The stock host drops array components for plug-ins without any callback; the gate now refuses any DSD with a component whose `maxOccurs` > 1. Arrow `list<…>` columns only with a host that delivers them (TECHNICAL 1.1). |
| W6 | Measure-less `WriteObservation` | Row with null measures |
| W7 | `WriteObservation(DateTime, …)` overload | Format with the given TimeFormat, same as the host's text writers |
| W8 | Observation concept other than TIME_PERIOD | See R1 |
| W9 | Second `StartDataset` in one response | Find which queries make the host do it; if any, a dataset column or refuse with a documented reason |
| W10 | Footer messages | Decide per footer type: stock behaviour for warnings vs errors |

## Deliberately excluded

| Area | Reason |
|---|---|
| Rule authorization, policy module, embargoed or preview data | Security: separate line, start-up gate stays |
| SOAP endpoints | Legacy transport; Arrow is a REST media type |

## Coverage scan (public dataflows, 2026-12-20)

Integration repository, branch `v0.1-parity`, `benchmarks/coverage/scan_dsds.py`,
run 50649300532. Structural gate only (S-rows above), counted per dataflow.

| Source | Dataflows classified | Accepted by v1 | + groups and dataset attributes | + all structural fixes |
|---|---|---|---|---|
| Eurostat | 8,142 | 100% | 100% | 100% |
| OECD (.Stat Suite) | 1,415 | 87% | 97% | 100% |
| ABS (.Stat Suite) | 1,228 | 65% | 100% | 100% |
| IMF | 102 | 1% | 100% | 100% |
| ECB | 104 | 13% | 100% | 100% |
| UNICEF | 58 | 91% | 100% | 100% |
| BIS | 29 | 34% | 100% | 100% |
| **All** | 11,078 | 92% | 99.6% | 100% |
| All except Eurostat | 2,936 | 72% | 98.5% | 100% |

Most frequent reasons outside Eurostat: dataset-level attributes (732
dataflows), groups (187), group-attached attributes (102), no TIME_PERIOD
dimension (43, OECD). ILO's full structure query was refused (HTTP 413) and
needs a per-dataflow scan; IMF has 132 dataflows whose DSD reference was not
in the response.

## Order of work

1. Coverage scan of public DSDs: done, see above. Dataset and group
   attributes come first.
2. Lab trace plug-in: record the exact callback sequence for groups, dataset
   attributes, annotations, several measures, AllDimensions and history.
3. S2/W3, S1/W2, S6, R1/W8, S3–S5/W4–W5, W1, R2–R3, rest.
4. Wide dictionaries from `v0.2-wide-dictionary`.
5. Full acceptance matrix: both APIs, all profiles, all fixtures.



## Expanded public structure scan (2026-12-20, frozen v0.1-RC estimate)

Run 50652014176, artifact 17376982086, with reproducible aggregation
`benchmarks/coverage-report/aggregate_profiles.py`. Per-organisation report
pages and all metrics: `doc/report/structure-profiles-summary.json`.
Numbers here correct for the sole OBS_VALUE 3.x MeasureRelationship syntax
on BIS converted structures.

| Organisation | Listed | Resolved | v1 estimated eligible |
|---|---:|---:|---:|
| Eurostat | 8,315 | 8,142 | 8,142 |
| ECB | 106 | 104 | 13 |
| OECD | 1,576 | 1,415 | 1,226 |
| ABS | 1,229 | 1,228 | 802 |
| ILO | 1,220 | 1,220 | 1,220 |
| UNICEF | 58 | 58 | 53 |
| IMF | 237 | 234 | 1 |
| BIS | 29 | 29 | 10 |
| INSEE | 230 | 0 | unknown |
| Bundesbank | 94 | 94 | 94 |
| StatCan | unknown | unknown | unknown |
| UN SDG (DF_SDG_GLH only) | 1 | 1 | 1 |
| **Known total** | 13,095 | 12,525 | 11,562 (92.3% of resolved) |
| **Excluding Eurostat** | 4,780 | 4,383 | 3,420 (78.0% of resolved) |

ILO per-flow resolution succeeded despite full metadata 413; IMF
references=datastructure and fallback recovered original missing references,
three newly seen 3.0-only dataflows still have unresolved DSDs. Eurostat
confirmed by the actual C# gate on 30 distinct sampled real DSDs (integration
50653023232; 30/30 accepted, no disagreement). Other rows are approximate.
Actual 3.x features require DSD evidence, not just a 3.0 catalogue. Full
Eurostat/ILO/IMF codelists and some 3.0 catalogues remain inaccessible; a
zero confirmed wide-codelist count is not proof that no wide lists exist.
No public observation values were fetched. The projection after all
structural fixes is conditional, not acceptance.

## Implementation evidence (parity branch)

- Trace run 50653522245: stock CSV and trace HTTP 200 for dataset, group,
  annotation and no-time fixtures, both APIs. Dataset attribute precedes
  first series; all group records precede first series in this fixture;
  no-time uses `AllDimensions` and explicit REF_DATE concept.
- Frozen old layout wire hashes saved from two independent runs (50653263260,
  50653507788), unfiltered simple/rich, five profiles per shape.
- S2 source CI 50654581901, deterministic 50654581898 passed. Original
  simple/rich S2 regression run 50654562513 passed; all ten full SHA-256
  digests compared against the frozen reference and matched.
- S1 source CI 50655201198, deterministic 50655201185 passed. The combined
  S2/S1 live acceptance 50655463520 passed both eight-row DSD fixtures:
  every DSD column and exact value matches stock CSV on both APIs, EOS and
  five-profile cross-API SHA equality. The group fixture intentionally
  uses different A/B codes. Direct writer tests additionally cover composite
  keys, multiple groups, optional missing groups and invalid callbacks.
  Only named groups with keys from the series dimensions and before-series
  host callbacks are accepted by this evidence; implicit/other group shapes
  still require testing.
- Eurostat 3.0 wildcard retry 50655599737 returned HTTP 400 again;
  unknown 3.0 model features are not counted as absence.

- Combined source regression integration 50655463408 **green** on
  simple/rich including all ten frozen v1 SHA digests, rollback and guard
  smoke. Full platform matrix remains after remaining parity work.
- Codelist refinement 50656110187 (artifact 17377934280) resolved all 55
  explicit ILO references (8 distinct wide lists; 1,220 flows hit), all
  40 IMF explicit references (13 wide lists; 2 flows hit), and 60 most
  frequently used Eurostat references (38 wide lists; at least 7,864 flows
  hit). Eurostat still has 951 other explicit references not individually
  resolved; IMF has 232 flows with no explicit enumeration reference.
  Inherited lists and unresolved references not counted as absent.

### Follow-up: INSEE/ISTAT structure catalogue and S6 candidate

INSEE DSD reference retry resolved all 230 (50658413299), estimated v1 eligible 230; ISTAT listed 5,099 but DSD and 3.0 catalogue timed out (50657421341), deliberately not classified. Expanded resolved denominator 12,755, estimated v1 eligible 11,792 (92.5%); excluding Eurostat 3,650/4,613 (79.1%). S6 no-time AllDimensions source tests 50658390761 and deterministic compare 50658390775 green; live stock CSV parity and old-wire checks pending 50658449942 and 50658449946. Existing named group/time and explicit regrouped query constraints remain until tested.


### S6 accepted; R1 observation-axis candidate (2026-12-20)

- S6 live run 50658449942 completed all four trace jobs successfully. NOTIME: eight exact stock CSV rows per query, default and explicit AllDimensions, both REST APIs, all five profiles; EOS and matching SHA across both APIs and both query spellings. Artifact 17379460755. S2 dataset and S1 named group passed again.
- S6 ordinary integration 50658449946 green simple/rich. Independently compared both downloaded sdmx30-probe.json files to frozen original artifacts: all 20 unfiltered response SHA-256 values match (2 shapes × 2 APIs × 5 profiles). Live rollback and public-only guard smoke passed.
- R1 stock trace artifact 17379201578 shows time-bearing DSD stock CSV HTTP 200 for default, AllDimensions, REF_AREA on both APIs. AllDimensions emits explicit TIME_PERIOD concept after other keys; REF_AREA emits implicit observation callback with TIME_PERIOD among series keys. Annotation fixture has structural annotations, *not* observation annotations; does not establish data-annotation support.
- R1 candidate commits standalone 834c6b9c4cbaa7f451db9ba2debaf397c7e4e9d1 and integration ea7cbe05e5ab6d2f9784c7e302f2bf5f39534c6a. Existing writer's fixed/dynamic slots support observed callbacks; conservative query gate permits regrouping only time-bearing structures with observation-level attributes (no dataset/group/series attrs). Invalid named dimensions refused. Direct named-axis tests across all profiles and invalid callback fail without EOS. Same changed adapter and test blobs in both repos. Standalone source 50659239943 and deterministic 50659239846 green. Live trace/CSV 50659277356 and compatibility/frozen-wire 50659277270 pending; do not mark R1 accepted before examining results. CI compares all rows and per-query cross-API SHA; preserves old default metadata. Combined regrouping with other attachment levels and additional non-time axes remain unproven.
- Next: verify R1 CI and old-wire artifacts; expand regrouping with series/dataset/group attributes *only* after lab trace proof. Then actual 3.x multi-measure/complex attributes/measure-dimension fixtures; source tests, frozen digests, both API CSV/JSON oracles. Wide dictionaries and final platforms/performance remain. No guarded host, public, tag or release changes.

### Short follow-up: R1 acceptance and metadata gaps

- R1 real-host trace and full CSV oracle completed successfully: 50659277356, incl. time-bearing observation-only DSD default, AllDimensions, REF_AREA; all five profiles, exact eight rows each, both APIs and per-query equal SHA/EOS. Dataset, group and no-time also passed again. This is not approval of regrouped series/group/dataset attributes or data annotations.
- Compatibility 50659277270 rich green, simple red at verify.py's stale negative AllDimensions assertion *before* its final golden check. Replaced with stronger positive full row/schema/profile/compression verification for simple's two newly supported axes (all five profiles); rich unsupported and unknown-axis negative preserved. Product source unchanged. Integration commit e91c049e0d313a340617cb6a17ff5da5d5da4f29; rerun 50660249764 pending. Do not mark entire R1 regression matrix green until new run completes.
- OECD/StatCan bounded metadata-only retry 50660435307 pending. OECD: one DSD-reference query, up to eight exact missing flow queries; retain already-resolved profiles; no extra codelist or observation requests. StatCan: official SDMX user guide https://www.statcan.gc.ca/en/developers/sdmx/user-guide gives PID-specific /structure/Data_Structure_13100101; two documented PIDs probed, sample results stay outside full catalogue totals. Do not assume 404 standard wildcard implies no support. No further ISTAT queries. No report numbers changed until evidence available.
- Next: inspect results, compare frozen digests and update report only with verified scan metrics. Then continue combined attachment levels and genuine SDMX 3.x multi-measure shapes on parity branch. Final complete platform/performance tests still required. No publish/release/tag operations.

### Results: R1 regression accepted; bounded metadata refinement complete

- R1 ordinary compatibility rerun 50660249764 green on simple and rich. Simple AllDimensions and REF_AREA each verify four complete rows, all five profiles, plus schema, dictionary/compression and EOS; rich/unknown axis negative checks retained. All ten old golden digests (both APIs) matched and rollback/public-only guard passed. R1 acceptance remains limited to time-bearing structures with observation-only attributes for regrouped queries; mixed attachment cases remain open.
- Bounded metadata run 50660435307, artifact 17379668201, green. OECD 1,549/1,576 DSD resolved (+134; 27 unresolved), 1,330 estimated frozen-RC eligible. StatCan PID 13100101 and 18100002 returned actual DSDs, both estimated eligible, respectively 4/3 dimensions and 9 attrs each. StatCan catalogue still unknown; sample is not representative and excluded from totals. Aggregate 11,896/12,889 = 92.3%, excluding Eurostat 3,754/4,747 = 79.1%. Approximate frozen-RC scope, not current parity acceptance. Updated aggregator and report JSON/renderer; private report render [50661339689](https://github.com/kurtaranexpress/sdmx-arrow/actions/runs/50661339689) pending. No more ISTAT work.
- Next engineering task: genuine 3.x multi-measure fixture and callback analysis on the pinned stock host. Only proceed to implementation once stock CSV/JSON and trace demonstrate semantics; keep existing outputs, guard, negative tests and mixed attachment limitations. No releases/tags/public changes.

## SDMX 3.0 several measures: stock host finding (2026-12-20, Claude)

Fixture: fictional SDMX-ML 3.0 DSD with two measures (`OBS_VALUE` decimal,
`OBS_COUNT` integer, one value missing), eight rows, imported through the
stock REST structure API and mapped with MAAPI; integration branch
`v0.1-parity`, trace mode `measures`. Runs: 50663126302 (oracle bodies and
callbacks in the log), 50663996361 (stock host), 50663906439 (lab proposal).

**Stock NSIWS 10.16 serves the data correctly only in its own SDMX 3.0
formats.** SDMX-CSV 2.0, SDMX-JSON 2.0 and SDMX-ML 3.0 return both measures,
on both REST APIs. SDMX-CSV 1.0 returns 422 on the 2.1 API and, on the 3.0
API, **200 with the `OBS_COUNT` column empty**; with `measures=OBS_COUNT` it
still writes `OBS_VALUE` and leaves `OBS_COUNT` empty. That is a stock data
loss, worth reporting upstream.

**Why a plug-in cannot do better today.** The host chooses SDMX 2.1 or 3.0
retrieval only from a fixed Accept-header table
(`AcceptHeaderToSdmxStandardMapper`, used in `RetrieverManager.BuildDataResponse`).
A plug-in media type is never in it, so the retrieval is always 2.1: the
writer gets one `WriteObservation(value)` per observation, the first measure
only, and no `WriteMeasureValue`. Declaring an SDMX 3.0 data type on the
format (`Compact30`) does not change this on the stock host (run
50663996361: still one value; it only removes the 2.1-API 422).

**Lab proof of a minimal host change.**
`benchmarks/arrow-trace/host-standard-proposal.patch` (8 lines in
`DataRequestController.ParseRequest`): when the Accept table gives no
standard and the chosen format declares SDMX 3.0, use 3.0. With it (run
50663906439) the 3.0-typed format receives `WriteObservation(time)` without a
value, then `WriteMeasureValue` for each measure, on both APIs and with
`AllDimensions`; `measures=OBS_COUNT` delivers only `OBS_COUNT`. Built-in
formats are unaffected (their media types are in the table).

**Owner decision (2026-12-20).** SDMX 3.0-only features that the host does not deliver to a plug-in are refused by design, as the stock SDMX 2.1 formats do; the host's bugs are not ours to fix or to copy. Parity is defined within the SDMX 2.1-class retrieval the host gives Arrow. The host proposal stays documented for later upstream contact.

**Consequence for v0.1.** Arrow keeps refusing several-measure DSDs (406)
on the stock host: offering them would repeat the CSV 1.0 data loss. Parity
for S4/W4/W5 needs either the upstream change or an operator-installed host
fix; it is not reachable by a plug-in alone. Not done: the product writer's
`WriteMeasureValue` path, an operator switch for fixed hosts, a writer guard
that aborts if a several-measure layout ever receives `WriteObservation(value)`.

**Next check (silent-loss risk).** Array (multi-value) attributes and
measures are also SDMX 3.0-only. The structural gate recognises several
measures, but it is not yet proven that it recognises array representations.
If the host collapses an array to one value in 2.1 retrieval, Arrow must
refuse such DSDs at the gate. Trace an array fixture before any other W5 work.

## SDMX 3.0 array values: silent loss found and closed (2026-12-20, Claude)

Fixture: fictional SDMX-ML 3.0 DSD, one measure `OBS_VALUE`, `OBS_STATUS` as
an array attribute (`maxOccurs="unbounded"`), mapped with MAAPI's N-column
array mapping (`ComponentMapping1Narray`): day one `[A]`, day two `[B, A]`.
Trace mode `arrays`. A single-column ("normal") mapping of an array component
is rejected by MAAPI itself, so every stock format answers 500 then.

- Stock NSIWS 10.16: SDMX-CSV 2.0 (`OBS_STATUS[]`, values `A;` and `B;A`),
  SDMX-JSON 2.0 and SDMX-ML 3.0 serve the arrays on both REST APIs; SDMX-CSV
  1.0 answers 422 on the 2.1 API.
- Plug-in formats on the stock host (runs 50668149939): **no callback at all
  for the array attribute**, 2.1- or 3.0-typed format alike. With the lab host
  proposal (50668157642) a 3.0-typed format receives `WriteComplexAttributeValue`.
- **Product before the fix: 200 with `OBS_STATUS` null in all eight rows** on
  the 3.0 API (all three tested profiles), while stock CSV 2.0 has values. The
  lab check failed the job as designed.
- Fix: `LayoutResolver.HasArrayComponent` refuses any DSD where a dimension,
  attribute or measure has `maxOccurs` unbounded or > 1. After the fix (run
  50668798551, all six trace modes green) Arrow answers 406 on both APIs for
  every profile; old wire digests unchanged (compatibility 50668798541).

## Scope decision for v0.1 (owner, 2026-12-20)

The remaining items are rare in published data and are already refused before
any data is sent (406 or fail-closed without EOS), so there is no silent-loss
risk. They stay refused and documented; work resumes only if a real
publisher needs one.

| Item | Why it can wait |
|---|---|
| S3 measure ID other than OBS_VALUE | Only possible in SDMX 3.0 DSDs (2.1 fixes the ID); 0 public dataflows refused for it in the scan |
| S5 measure dimension | Legacy 2.1 pattern; 0 public dataflows refused for it in the scan |
| S7 more than 128 dimensions/attributes | Not seen in the scan |
| W1 data annotations, R2/R3 history and as-of | Not part of ordinary public dissemination queries; refused |
| W7 DateTime overload, W9 several datasets, W10 footers | Not observed in any host trace so far; refused if they occur |
| R1 regrouping on DSDs with dataset/group/series attributes | Default query works; only the regrouped query is refused |

Remaining v0.1 work: integrate wide dictionaries without changing frozen
wire digests; full re-acceptance (platforms, clients, performance); README
and report updated from acceptance results, including the regrouped and
chart-based organisation section; release preparation (owner).

Re-acceptance of the parity code: `REACCEPTANCE-PARITY-2026-12-20.md` (all green).
