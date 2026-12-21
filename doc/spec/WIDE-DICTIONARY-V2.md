# Wide-dictionary profiles (v2 candidate) — experimental

Status: private candidate on branch `v0.2-wide-dictionary`. Not released, not
part of the v1 contract. Implements the non-normative design in section 7 of
`SDMX-ARROW-FLAT-V1.md` (branch `v0.1-profile-spec`). v1 profiles, their
media types, schemas and bytes are unchanged.

## Negotiation

| Accept / Content-Type | OBS_VALUE | IPC compression | Dictionary policy |
|---|---|---|---|
| application/vnd.apache.arrow.stream;profile=sdmx-wide-dict-zstd | decimal128(28,10) | Zstandard | wide |
| application/vnd.apache.arrow.stream;profile=sdmx-text-wide-dict-zstd | UTF-8 | Zstandard | wide |

Schema metadata is the v1 set, with `sdmx.arrow.profile` =
`WideDictionaryZstd` / `TextWideDictionaryZstd` and one additional key,
`sdmx.arrow.dictionary_policy` = `wide-v2`. Row layout, value and null rules
and streaming/error semantics are those of v1.

## Wide dictionary policy

Every coded non-time component whose declared codelist has 1 to
1,048,576 (`Codebook.MaxWideCodes`) codes is dictionary-encoded. The index
type is chosen per field from the codelist size:

| Codes | Index type |
|---|---|
| 1–128 | signed Int8 |
| 129–32,768 | signed Int16 |
| 32,769–1,048,576 | signed Int32 |

The complete codelist is the dictionary, ordered by ordinal code ID, stable
across batches; the dictionary values are encoded once per request and shared
by all batches. Empty or over-budget codelists use UTF-8, exactly as v1 does
above 128 codes; nothing is truncated or remapped. Empty and duplicate codes
are rejected. An observation code absent from the codelist fails the stream
(no EOS). The encoder refuses a v1 dictionary under a wide profile and a wide
dictionary under a v1 profile.

Disclosure: a wide dictionary can expose many more unused codes than v1. The
v1 requirement applies unchanged and is still an open acceptance gate: the
producer must not expose codes the requester is not authorized to see.

## Evidence (CI run 50596992052, synthetic, source-only)

- Core and adapter executables: index width at 1, 128, 129, 32,768 and 32,769
  codes; first/last/middle codes across a batch boundary; null and empty coded
  attributes; nullable measure; plain UTF-8 field alongside; budget edge
  (1,048,576 accepted, 1,048,577 refused); empty/duplicate codes; profile and
  policy mismatch both ways; unknown code fails closed; adapter roundtrip
  through host callbacks with Int16 indices.
- Independent consumer: PyArrow 22.0.0 read every test stream and checked
  index type, the complete ordinal dictionary, decoded codes, nulls and EOS.
- v1 byte parity: a deterministic 70,000-row, three-batch writer produced
  byte-identical streams (SHA-256) for all five v1 profiles when built
  against `main` (bf60a24) and against this branch.
- Indicative size/CPU, in memory, 400,000 rows, one 5,000-code dimension:
  1,184,864 bytes with the wide profile versus 2,241,720 bytes under v1
  (UTF-8 fallback), 47% smaller; warm encode time within run-to-run noise
  (wide 219–304 ms, v1 266–299 ms over two runs).

## JavaScript consumers

- CI now also reads every .NET test stream with apache-arrow 21.2.0 and
  fzstd 0.1.1 (the experimental DataBrowser's versions): signed Int8, Int16
  and Int32 indices, complete ordinal dictionary, decoded codes, nulls, two
  batches and EOS (`benchmarks/wide-dictionary/js/check_js.mjs`).
- Local check, not in CI: the DataBrowser's general reader
  (`cubeFromArrow` in `examples/arrow-databrowser/web/dynamic-arrow.js` of the
  integration repository) loaded PyArrow-built Int16 (300 codes) and Int32
  (40,000 codes) dictionary streams unchanged and returned exact per-code sums
  and complete group counts. It reads indices through the typed array, so it
  is width-independent.
- The fixed-fixture resident workers (`explorer-worker.js`,
  `indexed-resident-worker.js`) accept only Int8 indices and a Uint8 code map.
  They reject wide streams explicitly ("Unsupported dictionary index layout")
  rather than misreading them; widening them is separate DataBrowser work.

## Not yet done

- No HTTP, NSIWS integration, IIS or Kubernetes run with these profiles.
- The adapter now advertises seven Arrow media types instead of five;
  integration acceptance that enumerates formats must be updated.
- No benchmark with very large (>32,768) or sparse, mostly-unused codelists
  over HTTP, and no memory measurement.
