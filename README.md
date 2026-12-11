# Nexora Eval Lab

A local, offline-first platform for evaluating small language models for **Nexora**, the offline learning app for Zimbabwean secondary-school learners. It covers the whole loop: catalogue study materials → build reviewed benchmark questions → run models → mark answers (deterministically or with an independent AI judge plus human review) → compare models on academic quality *and* deployment cost.

Everything runs on your computer at `http://127.0.0.1:8765`. Internet is only used for optional model discovery/downloads and, if you enable it, an external AI judge.

Repository: **https://github.com/0718083803/AI-Model-Evaluation**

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
| `backend/nexora_eval/` | FastAPI app, services, job system |
| `backend/tests/` | pytest suite (113 passed, 1 skipped) |
| `frontend/` | React + TypeScript UI (`dist/` is what is served) |
| `data/` (created on first run) | SQLite database, logs, backups, downloaded models |
| `docs/` | Architecture, decisions, roadmap, reports, limitations |

Your original documents are only ever opened read-only. The scanner skips this application's own folder.

Model downloads, integrity checks, recovery and the meaning of each Model Laboratory state are
described in `docs/MODEL_LABORATORY.md` and `docs/MODEL_DOWNLOAD_RELIABILITY_REPORT.md`.

See `docs/KNOWN_LIMITATIONS.md` before relying on results.
