# Implementation roadmap & phase status

Legend: ✅ implemented and tested here · 🟡 implemented, not yet verified in the real environment · ⬜ not started

| Phase | Scope | Status |
|---|---|---|
| 0 Workspace & architecture | Environment audit (Windows x64 target; 32 source PDFs found; no existing project), architecture, schema, interfaces | ✅ |
| 1 Foundation | FastAPI, React UI with 11 sections, SQLite + migrations, persistent jobs, settings, Windows launcher | ✅ backend/UI · 🟡 `start.bat` not yet run on Windows |
| 2 Document Library | Folder picker, recursive scan, PDF/DOCX/TXT/MD/CSV/images, OCR, classification, metadata edit, provenance, permissions | ✅ (tested on 6 of your real PDFs) |
| 3 Dataset Studio | Exam extraction, textbook generation, reference/rubric drafting, review UI, validation, duplicates | ✅ extraction (378 questions from the real Heritage paper) · 🟡 AI generation tested only with scripted providers |
| 4 Model Laboratory | HF discovery, direct download (resume/checksum), local GGUF import, metadata, llama-server/Ollama/OpenAI runtimes, load/unload, test prompt, profiles, fit estimate | ✅ import/download/registry · 🟡 HF and llama-server not reachable from the build environment |
| 5 Benchmark Studio | Suites, versions, membership, seeded stratified splits, hidden test, publish/freeze, new versions | ✅ |
| 6 Evaluation Centre | Multi-model × multi-benchmark experiments, deterministic grading, AI judge (blind, validated), second judge, resumable execution, failure taxonomy | ✅ (scripted providers) · 🟡 real models |
| 7 Results & Leaderboards | Summaries, subject/topic/type/difficulty, deployment, consistency, question-level comparison, human adjudication, judge agreement, 8 leaderboards, CSV/JSON/HTML | ✅ |
| 8 Device Testing | ADB inspection, result-file import, manual entry, logcat, history | 🟡 built; **not verified on a device**; needs a benchmark mode in the companion app (see DEVICE_TESTING.md) |
| 9 QA & release | Regression suite, security checks, backups | ✅ automated tests · 🟡 Windows start/stop, real-model end-to-end, performance on large libraries |

## Next steps (in order)

1. On Windows: run `start.bat`, then `run_tests.bat`. Report any failure.
2. Download llama.cpp for Windows, set `llama-server.exe` in Settings, import or download one small GGUF (e.g. a 0.5–1.5B instruct Q4_K_M), and run a test prompt.
3. Scan the full study-materials folder (all 32 PDFs). Review classifications and record permissions.
4. Configure a judge provider. Draft answers for a first approved set of Heritage/Biology questions. Mark ~30 answers by hand as calibration to measure judge agreement.
5. Publish a first formal benchmark and run a 2–3 model comparison.
6. Add a benchmark mode to the companion app that writes `result.json` (schema in DEVICE_TESTING.md), then verify Phase 8 on a real phone.
7. Later: LLM-assisted classification fallback, CPU-utilisation sampling, PDF reports, Shona-language benchmark once a reviewed dataset exists.
