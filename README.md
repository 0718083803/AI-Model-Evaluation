# Eval Lab

A local, offline-first platform for evaluating language models. It is both a **general-purpose evaluation, benchmarking and research tool** (workspaces, imported datasets, pluggable evaluators, multi-model experiments, comparisons, human review, reports) and an **education workspace** for evaluating models on Zimbabwean secondary-school material.

The education workflow is unchanged: catalogue study materials → build reviewed benchmark questions → run models → mark answers (deterministically or with an independent AI judge plus human review) → compare models on academic quality *and* deployment cost. The general platform adds workspaces and dataset-typed experiments beside it, sharing the same local models, jobs, resource gates and reports.

Everything runs on your computer at `http://127.0.0.1:8765`. Internet is only used for optional model discovery/downloads and, if you enable it, an external AI judge.

Repository: **https://github.com/0718083803/AI-Model-Evaluation**

## Remote cloud benchmarking — Kaggle-only four-model configuration (2026-12-15)

**Implemented and tested locally; real Kaggle inference is still pending.** Nexora can export an
approved, frozen benchmark split as a checksummed JSONL bundle (with subject and `timeout_s`), run
**1–4 pinned models sequentially, one at a time, in a user-controlled Kaggle GPU notebook**, and
import the raw results back. Import re-validates the bundle and dataset hashes, record and prompt
hashes, model repository/revision, generation settings, timeout and complete question × repeat
coverage before storing anything; mock, tampered or incomplete files are refused. Academic scores
are computed locally on the imported text, while first-token latency, total latency, tokens/s,
input and output token counts, GPU peak and system RAM are reported separately as cloud deployment
metrics (not comparable with Android phone performance).

The local computer never downloads, installs, loads or hosts the four models for this workflow;
remote model entries are marked `remote_only`. The application exposes no inference endpoint and
uploads nothing by itself. Bundle preparation requires a frozen version with every selected record
approved for benchmarking. The configured catalogue is exactly four models — Qwen3-0.6B,
Gemma 3 1B IT (gated, Gemma Terms of Use), Qwen2.5-1.5B-Instruct and SmolLM2-1.7B-Instruct —
all pinned to verified Hugging Face revisions; **Llama 3.2 1B is excluded** from this initial
experiment. On 2026-12-15 the Mathematics version was approved on operator instruction (after an
automated correctness pre-check, not independent subject-expert validation) and frozen, and a
10-question Qwen3-0.6B smoke bundle was prepared (`exp_85311d043f3a4d918cf6`); the other four
subjects remain pending. **No remote smoke test has been run yet**, so no cloud benchmark result is
claimed. Use the **Remote cloud** sidebar page (or the API/CLI) to prepare bundles, open the
notebook, select models and subjects, and import results. Automated coverage is **204 passed,
1 skipped** backend and **8 passed** frontend.

See [docs/REMOTE_CLOUD_BENCHMARKING.md](docs/REMOTE_CLOUD_BENCHMARKING.md) and the Kaggle notebook
at `remote/kaggle/nexora_remote_benchmark.ipynb`.

## Phase 8 status (2026-12-13)

**Five-subject benchmark datasets built; human approval and model runtime tests remain pending.**
Five independent v1.0.0 datasets (Mathematics, English, Geography, History, Chemistry), 50 original
questions each with 30/10/10 splits, are installed in the **Nexora Five-Subject Benchmarks**
workspace. All 250 questions are structurally checked and explicitly **pending human review**; none
is approved and no subject version is frozen. The new **Subject benchmarks** page enforces the
approval gate and runs only the `test` split.

Qwen3 0.6B Q8_0 and Qwen2.5 1.5B Instruct Q4_K_M were downloaded from pinned official commits and
verified against their Hugging Face SHA-256 digests. Both are registered, but llama.cpp loading was
blocked by the RAM safety gate on this 7.4 GB host (needs ~1.5 GB and ~1.9 GB free respectively), so
neither is claimed as runtime-tested. Gemma 3 1B, Llama 3.2 1B and SmolLM2 1.7B are blocked because
their official repositories are gated or contain no GGUF; no unofficial substitute was used. Android
deployment is still unvalidated (no project and no attached device). Backend tests are **197 passed,
1 skipped**; frontend tests are **8 passed**.

See [MODEL_BENCHMARK_FINAL_REPORT.md](docs/MODEL_BENCHMARK_FINAL_REPORT.md),
[FIVE_SUBJECT_DATASET_REPORT.md](docs/FIVE_SUBJECT_DATASET_REPORT.md),
[DATASET_QUALITY_AND_PROVENANCE.md](docs/DATASET_QUALITY_AND_PROVENANCE.md),
[MODEL_INSTALLATION_REPORT.md](docs/MODEL_INSTALLATION_REPORT.md),
[BENCHMARK_SELECTION_GUIDE.md](docs/BENCHMARK_SELECTION_GUIDE.md),
[MODEL_EVALUATION_PROTOCOL.md](docs/MODEL_EVALUATION_PROTOCOL.md) and
[ANDROID_DEVICE_COMPATIBILITY.md](docs/ANDROID_DEVICE_COMPATIBILITY.md). The Phase A audit is in
[MODEL_BENCHMARK_PHASE_A_AUDIT.md](docs/MODEL_BENCHMARK_PHASE_A_AUDIT.md).

## Phase 6 status (2026-12-12)

**Release decision: READY FOR SUPERVISED EXTERNAL PILOT.** External human validation is **not yet
completed** — no independent participant has used the application. Phase 6 fixed the six Phase 5
usability/correctness issues, added an evaluator reliability suite and prepared two frozen pilot
datasets plus the general and education protocols, participant guides and observation/feedback
templates. Backend tests are **193 passed, 1 skipped**; the evaluator reliability suite is **32
passed**; frontend tests are **8 passed**; the production build is clean. Pre/post backups were
verified and an isolated restore served healthily.

This is not a public or multi-user release. See [PHASE_6_FINAL_REPORT.md](docs/PHASE_6_FINAL_REPORT.md),
[PHASE_6_ISSUE_REMEDIATION.md](docs/PHASE_6_ISSUE_REMEDIATION.md),
[PHASE_6_EVALUATOR_RELIABILITY.md](docs/PHASE_6_EVALUATOR_RELIABILITY.md) and
[PHASE_6_RELEASE_DECISION.md](docs/PHASE_6_RELEASE_DECISION.md). The Phase 5 internal pilot evidence
remains in [PHASE_5_PILOT_REPORT.md](docs/PHASE_5_PILOT_REPORT.md).

## Phase 5 status (2026-12-12)

**Release decision: READY FOR LIMITED, SUPERVISED PILOT.** The internal Phase 5 pilot verified the
workspace → dataset → frozen version → experiment → results → human review → export → reopen
workflow on the live installation, including a one-question real SmolLM2 inference, honest failure
recording, workspace isolation and 18/18 live security checks. This section is retained as the
history of the internal pilot; the Phase 6 decision above supersedes it.

This is not a public or multi-user release. External human validation, real multi-model comparison,
OCR, physical-reboot and ADB/device testing remain outstanding. Known P2/P3 usability issues and the
pilot evidence are documented in [PHASE_5_PILOT_REPORT.md](docs/PHASE_5_PILOT_REPORT.md),
[PHASE_5_TEST_RESULTS.md](docs/PHASE_5_TEST_RESULTS.md),
[PHASE_5_ISSUE_REGISTER.md](docs/PHASE_5_ISSUE_REGISTER.md) and
[PHASE_5_RELEASE_DECISION.md](docs/PHASE_5_RELEASE_DECISION.md).

This is a local-first application. There is no hosted public instance: each tester runs it on their own computer. The repository does not contain model files, databases, your documents or experiment results; those stay in the ignored `data/` folder.

## Quick start (Windows)

0. Clone the repository and enter it:
   ```bat
   git clone https://github.com/0718083803/AI-Model-Evaluation.git
   cd AI-Model-Evaluation
   ```
1. Install **Python 3.11+** from python.org (tick *Add python.exe to PATH*).
2. Double-click **`start.bat`**. The first run creates `backend\.venv` and installs dependencies (needs internet once). Your browser opens the app.
3. Optional tools (configure their paths in **Settings**):
   - **llama.cpp** `llama-server.exe` (from github.com/ggml-org/llama.cpp/releases): runs local GGUF models. A Windows x64 build is bundled in `tools\llama.cpp`; on other systems install your own and set the path.
   - **Tesseract OCR**: only for scanned PDFs (your current PDFs all have a text layer).
   - **Ollama**: an alternative local runtime.
   - **Android platform-tools (adb)**: device testing.

Model files are not included. In **Model Laboratory**, import a local `.gguf` or download one; the smoke benchmark uses **Qwen2.5-0.5B-Instruct Q4_K_M**. On this 7.4 GB test computer it needs about 1.4 GB free RAM before the app will start it.

The frontend is pre-built (`frontend/dist`), so Node.js is not needed to run the app. To change the UI: `cd frontend && npm install && npm run build`.

## General evaluation platform

The sidebar has two groups. **Platform** covers Dashboard, Workspaces, Datasets, Models, Dataset experiments, Subject benchmarks, Comparisons, Benchmark evaluation, Human Review, Analytics, Reports and Settings. **Education tools** keeps the original Document Library, Dataset Studio, Benchmark Studio, Results/Leaderboards, Model Downloads, History and Device Testing.

1. **Workspaces** → the seeded *education* workspace owns all pre-existing records. Create a general workspace for unrelated work; datasets and experiments are isolated per workspace.
2. **Datasets** → import CSV/JSON/JSONL/XLSX or paste JSON, map input/reference/metadata fields, review rejected rows, assign reproducible splits, freeze the version.
3. **Dataset experiments → New experiment** → choose a frozen dataset version, split, models, generation settings and evaluator; run live or as a marked dry run.
4. **Experiment detail** → compare models by score, coverage, failures, latency, tokens/s and memory; inspect prompts/responses/evaluations; reveal blind identities only when audited.
5. **Human Review → Analytics → Reports** → adjudicate uncertain items and export CSV/JSON/JSONL/XLSX/Markdown/HTML/PDF.

Exports never convert timeouts, failures or skipped items into zero, and unavailable metrics (for example GPU/VRAM on this runtime, or cost for local models) are shown as unavailable rather than estimated.

See [PLATFORM_USER_GUIDE.md](docs/PLATFORM_USER_GUIDE.md) for the full walkthrough, [PLATFORM_ARCHITECTURE.md](docs/PLATFORM_ARCHITECTURE.md) for the design, and [PLATFORM_TRANSFORMATION_REPORT.md](docs/PLATFORM_TRANSFORMATION_REPORT.md) for verification and known limitations. Rename/upgrade details are in [DEBRANDING_AUDIT.md](docs/DEBRANDING_AUDIT.md) and [DEBRANDING_REPORT.md](docs/DEBRANDING_REPORT.md).

## Ten-question smoke test

After the first launch has created `data\`, run this once from the repository root to add the published `QWEN_0.5B_SMOKE_TEST_V1` benchmark (10 questions, 200 marks, validation split):

```bat
backend\.venv\Scripts\python.exe scripts\create_smoke_dataset.py
```

Then in **Evaluation Centre**: select the installed Qwen model, benchmark `QWEN_0.5B_SMOKE_TEST_V1`, split `validation`, temperature 0.2, max tokens 256, context 2048, seed 42, one repeat. After the run, open **Results** for per-response evidence and human review. The reference outcome is documented in `reports/QWEN_0.5B_SMOKE_TEST_V1_REPORT.md`.

## Typical workflow

1. **Document Library** → choose your study-materials folder → *Scan & classify*. Review each proposed classification and record permissions. Approve documents.
2. **Dataset Studio** → *From examination papers* (deterministic extraction) or *From textbooks* (AI generation). Draft reference answers/rubrics with AI, then review and **approve each question yourself**.
3. **Benchmark Studio** → create a suite, add approved questions, assign reproducible splits, **publish** (freezes the version).
4. **Model Laboratory / Downloads** → import a `.gguf`, download from Hugging Face, or register an Ollama model. Run a test prompt to verify it actually runs.
5. **Settings → AI providers** → optionally configure a judge (any OpenAI-compatible API or a local model).
6. **Evaluation Centre** → pick models + benchmarks + prompt template → run.
7. **Results & Leaderboards** → scores by subject/topic/type/difficulty, deployment metrics, consistency, answer-by-answer inspection, human adjudication, CSV/JSON/HTML export.

## Where things live

| Path | Contents |
|---|---|
| `backend/eval_lab/` | FastAPI app, services, job system |
| `backend/tests/` | pytest suite (193 passed, 1 skipped) |
| `frontend/` | React + TypeScript UI (`dist/` is what is served) |
| `data/` (created on first run) | SQLite database, logs, backups, downloaded models |
| `docs/` | Architecture, decisions, roadmap, reports, limitations |

Your original documents are only ever opened read-only. The scanner skips this application's own folder.

Model downloads, integrity checks, recovery and the meaning of each Model Laboratory state are
described in `docs/MODEL_LABORATORY.md` and `docs/MODEL_DOWNLOAD_RELIABILITY_REPORT.md`.

See `docs/KNOWN_LIMITATIONS.md` before relying on results.
