# Five-Subject Dataset Report

Date: 2026-12-13
Dataset version: 1.0.0
Build seed: `20261213`

## 1. Summary

| Subject | Questions | Train | Dev | Test | Canonical SHA-256 |
| --- | ---: | ---: | ---: | ---: | --- |
| Mathematics | 50 | 30 | 10 | 10 | `9bb60ed82f5a6de3a23eba4d86d3eb7e8b9e7335062f9506cc32fb7c77a1d5cb` |
| English | 50 | 30 | 10 | 10 | `5b633b1cd79a501e0b184f64bbb2dd1f9b1a0433e1c988ae8622b7eb51ecc2fc` |
| Geography | 50 | 30 | 10 | 10 | `cf7e54eae9838a93c060dbdedf1587724775dcb6d1afb25a9c34f87af8b3c01f` |
| History | 50 | 30 | 10 | 10 | `edf247abf1fd72f11c731b503d82c74e766101d4c689c6fc67b6609c3b2c4be8` |
| Chemistry | 50 | 30 | 10 | 10 | `2d688efd922bfe424e0544a28b2485d61656f65e7535848501a9ee3738e0626f` |
| **Total** | **250** | **150** | **50** | **50** | — |

The canonical hash is the exact SHA-256 of the canonical record payload used by
`GET /api/subject-benchmarks` (id, input, reference, metadata, split, sorted). It was verified against
the live API for all five subjects. The raw source file hashes are listed in section 6.

## 2. Files

```
datasets/five_subject/
  manifest.json
  mathematics/questions.v1.0.0.json   card.json
  english/questions.v1.0.0.json       card.json
  geography/questions.v1.0.0.json     card.json
  history/questions.v1.0.0.json       card.json
  chemistry/questions.v1.0.0.json     card.json
```

Each question row contains: unique ID, subject, question, reference answer, reference explanation,
topic, difficulty, question type, max marks, rubric (marks sum equals max marks), evaluation method,
provenance, verification status, review status, verification note, dataset version and split.

## 3. Topics and evaluator coverage

- **Mathematics** (14 topics): arithmetic, fractions, percentages, decimals, ratio, proportion,
  algebra, equations, inequalities, geometry, mensuration, statistics, probability, word problems.
  Evaluators: 33 numeric, 17 normalized match.
- **English** (10 topics): grammar, parts of speech, tenses, sentence construction, punctuation,
  vocabulary, reading comprehension, error correction, summary writing, composition.
  Evaluators: 45 normalized match, 5 human review (extended writing).
- **Geography** (10 topics): physical geography, human geography, weather and climate, landforms,
  environmental processes, population, settlement, agriculture, natural resources, map skills.
  Evaluators: 32 reference-token lexical F1, 5 normalized match, 2 numeric, 11 human review.
- **History** (8 topics): historical knowledge, chronology, causes and consequences, change and
  continuity, historical interpretation, source analysis, structured explanations, evidence-based
  answers. Evaluators: 23 reference-token lexical F1, 7 normalized match, 1 numeric, 19 human review
  (extended writing).
- **Chemistry** (10 topics): atomic structure, elements and compounds, periodic table, bonding,
  formulae, equations, acids/bases/salts, reactions, separation techniques, quantitative chemistry.
  Evaluators: 25 normalized match, 13 reference-token lexical F1, 5 numeric, 7 human review.

Difficulty is `easy`/`medium` only in v1.0.0; no question is labelled `hard` without human review.

## 4. Split construction

- Order is shuffled per subject with `random.Random(20261213 + sum(ord(c) for c in slug))`.
- Counts are fixed at 30 train / 10 dev / 10 test and assigned without replacement.
- Splits are persisted on each record and included in the canonical hash.
- Subject datasets never share records; each experiment targets exactly one version.

## 5. Lifecycle and approval state

Workspace: `Nexora Five-Subject Benchmarks` (`ws_8ff02fa38c364493b6af`).

| Subject | Dataset | Version | Records | State |
| --- | --- | --- | ---: | --- |
| Mathematics | `ds_51b5b020b9af4bd1921c` | `dsv_032e727b43b9407ca1e4` | 50 | ready, not frozen |
| English | `ds_b9dfa7d80e9046a5a8fe` | `dsv_4997d7a28f48452e81a9` | 50 | ready, not frozen |
| Geography | `ds_afee56b5fb6f4a17961e` | `dsv_750a66b77b33411e8825` | 50 | ready, not frozen |
| History | `ds_43e886d07da646d1a300` | `dsv_ffece9b0f3be4325bbab` | 50 | ready, not frozen |
| Chemistry | `ds_621af96794334b20ae8e` | `dsv_3f5e191263a147809c29` | 50 | ready, not frozen |

All 250 records are `automatically_checked` with `review_status: pending_human_review`. Approved
count is 0 for every subject. Freeze is blocked by the approval gate until a human sets every record
of the subject to `approved_for_benchmarking` through
`POST /api/dataset-versions/{version_id}/review`.

**No question is approved for benchmarking yet.** The subject page and API report this explicitly.

## 6. Reproducibility

Build and import:

```bash
cd backend
./.venv/Scripts/python.exe ../scripts/build_five_subject_datasets.py
./.venv/Scripts/python.exe ../scripts/seed_five_subject_datasets.py
```

Both scripts are idempotent. Re-running the build regenerates identical question content and hashes.
The seed script detects an existing version with the same source SHA-256 and skips re-import.

Source artifact SHA-256 (`questions.v1.0.0.json`):

| Subject | Source SHA-256 |
| --- | --- |
| Mathematics | `6650b726b6f540d2d2aeea71c4e33dad7198e5ea5f1f51ecc1edcd5b332f7452` |
| English | `88b7af73e2509086738e77cba458fdf0b7cbbc94a2bcae206cfb84afc278a5fe` |
| Geography | `7b6d3bfeb1587c73262fda5e0e02f8c592e73b823228638f291456c4ca2324a5` |
| History | `2f14eaabb72ac0ce75acfd7b84079277ba57ae45a0790824ca1717d3d149bfe0` |
| Chemistry | `f01e787586ac1f54d6cd391a4594c9ce53c4055ba866b18aaea6cbda4dece3ee` |

Canonical and source hashes measure different shapes. The API reports both
(`dataset_sha256` / `canonical_dataset_sha256` and `source_artifact_sha256`). Cards also carry
`source_rows_sha256`, the hash of the serialized rows as written to disk.

## 7. Known limitations

- Human review has not occurred. Educational accuracy, marking accuracy and curriculum fit are
  unverified beyond structural checks.
- Most objective items use lexical scoring. Lexical scoring is not semantic equivalence; geography
  and history extended answers are deliberately marked for human review.
- Code execution is not available for any code-generation items (none are included in v1.0.0).
- No Android dataset bundle has been produced or validated on a device.
