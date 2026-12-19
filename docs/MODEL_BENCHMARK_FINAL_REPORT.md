# Model Benchmark Final Report — Five Subjects, Selection and On-Device Models

Date: 2026-12-13
Branch: `claude-generation` (latest commit `3e81e44`)
Schema: 5

## 1. Outcome summary

| Deliverable | Result |
| --- | --- |
| Five subject datasets, 50 questions each | Complete: 250 original questions, v1.0.0, 30/10/10 splits. |
| Human approval | **Not done.** All 250 records are `automatically_checked` / `pending_human_review`; 0 approved. |
| Freeze / official benchmarking | Blocked by design until a human approves every record. |
| Subject benchmark selection UI/API | Implemented and verified by tests and live API. |
| Dataset hash consistency | Fixed. Source artifact and canonical API hashes are now separately labelled and verified. |
| Qwen3 0.6B Q8_0 | Downloaded, size + SHA-256 verified, registered. Runtime load blocked by RAM gate. |
| Qwen2.5 1.5B Instruct Q4_K_M | Downloaded, size + SHA-256 verified, registered. Runtime load blocked by RAM gate. |
| Gemma 3 1B IT | Blocked: official repo gated and no official GGUF. |
| Llama 3.2 1B Instruct | Blocked: official repo gated and no official GGUF. |
| SmolLM2 1.7B Instruct | Blocked: no official GGUF in the official repo. |
| Android deployment | Not performed. No Android project and no attached device. |
| Tests | Backend **197 passed, 1 skipped**; frontend **8 passed**; production build clean. |

## 2. Datasets

| Subject | Canonical SHA-256 | Source file SHA-256 |
| --- | --- | --- |
| Mathematics | `9bb60ed82f5a6de3a23eba4d86d3eb7e8b9e7335062f9506cc32fb7c77a1d5cb` | `6650b726b6f540d2d2aeea71c4e33dad7198e5ea5f1f51ecc1edcd5b332f7452` |
| English | `5b633b1cd79a501e0b184f64bbb2dd1f9b1a0433e1c988ae8622b7eb51ecc2fc` | `88b7af73e2509086738e77cba458fdf0b7cbbc94a2bcae206cfb84afc278a5fe` |
| Geography | `cf7e54eae9838a93c060dbdedf1587724775dcb6d1afb25a9c34f87af8b3c01f` | `7b6d3bfeb1587c73262fda5e0e02f8c592e73b823228638f291456c4ca2324a5` |
| History | `edf247abf1fd72f11c731b503d82c74e766101d4c689c6fc67b6609c3b2c4be8` | `2f14eaabb72ac0ce75acfd7b84079277ba57ae45a0790824ca1717d3d149bfe0` |
| Chemistry | `2d688efd922bfe424e0544a28b2485d61656f65e7535848501a9ee3738e0626f` | `f01e787586ac1f54d6cd391a4594c9ce53c4055ba866b18aaea6cbda4dece3ee` |

The canonical hashes match the live subject API exactly. Each subject has 30 train, 10 dev and 10
test records, assigned with seed `20261213` and no replacement. All questions are original and carry
the provenance note; no ZIMSEC paper, textbook or third-party question bank was copied.

Details: [FIVE_SUBJECT_DATASET_REPORT.md](FIVE_SUBJECT_DATASET_REPORT.md) and
[DATASET_QUALITY_AND_PROVENANCE.md](DATASET_QUALITY_AND_PROVENANCE.md).

## 3. Benchmark selection

`/subject-benchmarks` shows the five subjects, versions, approved/pending/rejected counts,
topic/difficulty/split/evaluator distributions, hashes, seeds, prior experiments and registered
models. A subject experiment always references one frozen version and the `test` split; there is no
path that mixes subjects. The page offers a workspace switch when the current workspace lacks the
datasets and never silently crosses workspaces.

The new review endpoint records human decisions and the freeze gate refuses any version that is not
fully `approved_for_benchmarking`. These paths are covered by automated tests, including a proof
that a Mathematics experiment contains only Mathematics test records and that a per-record `human`
evaluator yields `pending_review` rather than a fabricated score.

Guide: [BENCHMARK_SELECTION_GUIDE.md](BENCHMARK_SELECTION_GUIDE.md).

## 4. Model installation

| Model | Status | Evidence |
| --- | --- | --- |
| Qwen3 0.6B Q8_0 | File verified, registered; not runtime-tested | 639,446,688 bytes; SHA-256 `9465e63a…b031` matches HF LFS digest. Load gate: needs 1,506 MB free at n_ctx=512, 719 MB available. |
| Qwen2.5 1.5B Q4_K_M | File verified, registered; not runtime-tested | 1,117,320,736 bytes; SHA-256 `6a1a2eb6…407e` matches HF LFS digest. Load gate: needs 1,948 MB free at n_ctx=512, 797 MB available. |
| Gemma 3 1B IT | Blocked | Gated manual access; no GGUF in official repository. |
| Llama 3.2 1B Instruct | Blocked | Gated manual access; no GGUF in official repository. |
| SmolLM2 1.7B Instruct | Blocked | No GGUF in official repository. |

Both downloads came from pinned official commits, not `main`, and were verified by full SHA-256
before registration. Because single-connection throughput was ~50 KB/s, the transfers were resumed
with parallel HTTP range requests from the same official URL; the final files were assembled and
accepted only on exact size and checksum.

**These models are not claimed as fully installed/tested.** The Phase 8 criterion requires integrity,
loading and basic inference. Loading was correctly blocked by the app's RAM safety gate, and no
unrelated process was terminated and no safety check was bypassed to force a load. Exact shortfalls:
~0.79 GB for Qwen3 0.6B and ~1.15 GB for Qwen2.5 1.5B at the smallest tested context.

Manifest: `reports/model_manifest.json`. Details:
[MODEL_INSTALLATION_REPORT.md](MODEL_INSTALLATION_REPORT.md).

## 5. Reproducible evaluation

The existing generic experiment engine was reused rather than duplicated. It records educational
outcomes separately from TTFT, latency, tokens/s and peak RSS, exports CSV/JSON, and never converts
timeouts, empty responses, missing references or unsupported capabilities into zero. Judge
independence is enforced. See [MODEL_EVALUATION_PROTOCOL.md](MODEL_EVALUATION_PROTOCOL.md).

No official benchmark result exists yet, because the datasets are not approved and frozen and the
two verified models could not pass the RAM gate. No fake scores were generated.

## 6. Android

No Android application project exists and `adb devices` returned no devices. No deployment,
installation, performance or compatibility claim is made. The datasets, protocol and exports are
device-agnostic and can be reused once an Android runtime and physical-device test are available.
See [ANDROID_DEVICE_COMPATIBILITY.md](ANDROID_DEVICE_COMPATIBILITY.md).

## 7. Verification performed

- Backend suite: **197 passed, 1 skipped** (`backend/.venv/Scripts/python.exe -m pytest -q`).
- Frontend suite: **8 passed** (`npm test -- --run`).
- Production build: clean (`npm run build`).
- Live API: five subjects, 50 records each, 0 approved, 50 pending, `freeze_ready: false`.
- Hash consistency: computed canonical hash from stored records for all five versions and matched
  the API exactly.
- UI structure: sidebar and Subject benchmarks route render; the missing-workspace prompt offers
  the correct benchmark workspace. Pointer-level browser interaction was unavailable because the
  in-app Browser surface was not visible, so the page was verified structurally and through the API
  rather than by clicking through the approval flow.
- Model files: full SHA-256 recomputed and matched the HF LFS digests.
- Model registry: both new models show `metadata_ok`, `sha256_verified`, `installed`.

## 8. Exact steps to run the first benchmark

1. Start the app (`start.bat` or `backend/.venv/Scripts/python.exe -m eval_lab`).
2. Open **Subject benchmarks** and switch to **Nexora Five-Subject Benchmarks**.
3. Select a subject, review all 50 questions, and approve them (or reject and replace any that fail
   review). Approval is a real human decision and is audited.
4. Freeze the approved version.
5. Free close other applications until at least ~1.5 GB is free for Qwen3 (or ~2 GB for Qwen2.5),
   then load/smoke-test the model in Model Laboratory. Do not raise the safety gate.
6. Select the ready model(s) and run the subject benchmark on the `test` split with repeats ≥ 1.
7. Export CSV/JSON from the experiment page and report educational and performance metrics
   separately.

## 9. Limitations

- Human educational review and approval are outstanding for all 250 questions.
- Qwen3 and Qwen2.5 1.5B are not runtime-verified on this host because of available RAM.
- Gemma 3, Llama 3.2 and SmolLM2 1.7B cannot be installed from official repositories in GGUF form.
- No Android or physical-device validation has occurred.
- Lexical evaluators are not semantic; extended answers require human marking.
- No official benchmark scores exist yet.
