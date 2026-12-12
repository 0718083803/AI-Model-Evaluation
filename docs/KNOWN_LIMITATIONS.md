# Known limitations (honest status)

## Acceptance criteria

| # | Criterion | Status |
|---|---|---|
| 1 | Starts locally on Windows | ✅ backend, built UI and tests run on Windows 11; `start.bat` itself not exercised |
| 2 | Accessible in Chrome/Edge | ✅ (verified in Chromium; Model Laboratory re-verified against real data) |
| 3 | Select an educational source folder | ✅ folder browser + path field |
| 4 | Classify textbooks and exam papers | ✅ rule-based, with confidence and evidence; tested on 6 real PDFs |
| 5 | Review classifications | ✅ |
| 6 | Extract questions from exam papers | ✅ 378 from the real Heritage compilation |
| 7 | Generate original questions from textbooks | 🟡 batch pipeline with local models; real Qwen2.5-0.5B run completed, but 0 acceptable questions |
| 8 | Generate reference answers and rubrics | 🟡 same as 7 |
| 9 | Review and approve questions | ✅ |
| 10 | Multiple benchmark suites | ✅ |
| 11 | Import a GGUF model | ✅ |
| 12 | Discover and download a Hugging Face model | ✅ real Qwen download repaired, SHA-256 verified, installed and discovered (see MODEL_DOWNLOAD_RELIABILITY_REPORT.md); HTTP/resume/failure paths covered by 31 local tests. HF *search* API still tested only against recorded responses |
| 13 | Configure an external judge API | ✅ |
| 14 | Same benchmark against multiple models | ✅ one real model end to end through the app (10/10 Qwen responses); 🟡 real multi-model comparison still not run |
| 15 | Auto-mark objective answers | ✅ |
| 16 | Judge evaluates subjective responses | ✅ with scripted judge; 🟡 real judge quality must be calibrated |
| 17 | Inspect individual answers and scores | ✅ including per-response provider, context, settings, real-inference flag and human review status |
| 18 | Compare models | ✅ |
| 19 | Save and reopen experiment results | ✅ |
| 20 | Generate reports | ✅ CSV/JSON/HTML plus a Markdown smoke-test report (no PDF yet) |
| 21 | Experiments survive restarts | ✅ verified across an app restart for the real smoke experiment, and by resumable-job tests (not a real Windows reboot) |
| 22 | API keys not exposed | ✅ |
| 23 | Original documents unchanged | ✅ byte-identical check in tests; files opened read-only |
| 24 | Usable offline for local model testing | ✅ by design (no CDN assets, no fonts, no online calls unless HF/external judge used) |

## Specific limitations

- **llama.cpp runtime**: the app-managed load path (through `provider_for_model` → `llama-server`,
  with the resource gate, health check and RSS sampling) is now verified with the real Qwen2.5-0.5B
  model by the Phase 2 smoke experiment. That run used an isolated data directory because the
  already-running app instance serves pre-change code; the production app must be restarted before
  the new endpoints and UI are live there. The separate Model Laboratory **Load / test prompt**
  button remains unexercised by a click-through.
- **Hugging Face**: the response format was coded from the public API. Gated models need a token (Settings). Split GGUF files (`-00001-of-0000N`) must be downloaded part by part and are not yet merged or loaded as a set.
- **Downloads across two app instances**: duplicate active downloads are refused inside one process and at job submission, but `_ACTIVE_DOWNLOADS` is per-process. Two app instances pointed at the same models folder are not mutually locked; run a single instance (the launcher does). Startup reconciliation recovers valid files whose registry write failed.
- **Download pre-flight**: free disk space is checked when a download is submitted (remaining bytes + 64 MB margin), not re-checked continuously. `Retry-After` is honoured as integer seconds; HTTP-date values fall back to exponential back-off.
- **Downloads UI**: the table and diagnostics/repair APIs are covered by tests and the production build is clean, but tab/Details clicks could not be exercised in the in-app Browser because its panel had no attached viewport in this session. Model Laboratory was verified structurally with real data.
- **Classification** is heuristic. "Notes" has no category of its own, so learner notes may be proposed as teacher notes. Exam board/year are only proposed when printed. There is no LLM fallback yet.
- **Exam extraction**: diagrams and tables are flagged and the question is marked non-auto-scorable. Images are not extracted into the question. Multi-column layouts, Shona-language papers and papers without `[n]` marks need more manual correction. Questions without printed marks stay at "marks missing" until a reviewer sets them.
- **Legacy `.doc`** files are catalogued but not parsed.
- **OCR** quality depends on Tesseract. OCR is used only for pages without a text layer. Your sampled PDFs all had text layers.
- **AI judge** scores are estimates. Use the calibration workflow (human marks on a sample) and check agreement before relying on judge-heavy benchmarks. Numeric answers with a wrong final value get 0. Partial credit for working is not yet given.
- **Deployment metrics**: CPU and GPU utilisation are not sampled. GPU is not auto-detected. RSS is measured for llama-server only (not Ollama or remote endpoints). TTFT includes prompt processing. `cache_prompt` is disabled for fair per-question timing.
- **Retrieval (education-integrated mode)** is a simple BM25 over approved notes/textbooks. It approximates, but is not, the companion app's own retrieval.
- **Hidden test protection** applies to benchmark/experiment views and exports. The Dataset Studio authoring view still shows all questions.
- **Device testing** has not been verified with a phone. It needs a benchmark mode in the companion app (see DEVICE_TESTING.md).
- **Scale**: list endpoints load full tables. They are fine for thousands of questions but not yet paginated server-side for very large libraries.
- **Single user**: no accounts; reviewer recorded as `local-user`.
- **Licensing**: the app records permissions but cannot determine them. Most of your current PDFs have unknown permission status, so anything derived from them is flagged for private research use only.

## Free model integration (2026-12-11)

- **Real local inference is now verified end to end** (Phase 2 smoke test: 10/10 responses through
  the app-managed `llama-server`, 45.75%). Earlier, the resource safeguard had refused to start
  Qwen2.5-0.5B at ≈0.4–0.6 GB free RAM. See PHASE_2_ACCEPTANCE_REPORT.md.
- **No human academic review** of generated content has happened. Small models (0.5B–1B) make factual and arithmetic mistakes. The deterministic checks catch only some of them.
- **Verification is not independent** while only one model family (Qwen) is installed. Verifier agreement is never proof of correctness.
- **Permissions:** the 378 questions extracted earlier are from documents with UNKNOWN permission. They cannot get generated answers or join benchmarks until permission is recorded.
- **Visuals** (diagrams, graphs, tables in images) are not extracted. Dependent questions are flagged `NEEDS_SOURCE_VISUAL_REVIEW` and skipped until a reviewer transcribes the visual.
- **RAM estimates** are conservative approximations, not measurements. GPU offload detection is not implemented.
- **Seeds** are recorded, but generation is not bit-for-bit reproducible across llama.cpp builds or thread counts.
- Grounding and unit checks are heuristics in English only.

## Phase 2 smoke acceptance (2026-12-11)

- **Isolation and restart status.** The ten-question real run used `.phase2-acceptance/data` on
  port 8877 because the app instance already running on 8765 serves pre-change code; it was not
  disturbed. Evidence, results and the report are real, but the production instance still needs a
  restart before the new review endpoint, split preview and acceptance columns are live. No
  production evaluation data was created by the smoke run.
- **Resource gate.** The first load attempt was correctly refused (≈763 MB free; needs ≈843 MB +
  518 MB margin) and recorded as 10 runtime failures, not scores. The gate passed later at ≈1.47 GB
  free and was never bypassed. On this 7.4 GB computer, real model runs require closing other
  programs first; this is by design, not a bug.
- **Small sample.** One model, one repeat, ten questions. 45.75% is a workflow check, not a model
  ranking; variance and stability are unmeasured.
- **Observed model errors.** The same run shows why human review matters: 3x+7=22 answered 8;
  15% off $40 answered $36; 120 m / 20 s answered 60 m/s; the knife question invented "diamond or
  other hard material"; xylem was described as carrying sugars; the "what if you don't know"
  question never acknowledged uncertainty. Most were caught by facts/concepts, but the marker is
  rule-based and can miss paraphrases or misread formatting.
- **Human review is pending for all ten responses.** No human academic judgement has been recorded,
  so none is reported as accepted or rejected. Review status is stored separately and never changes
  the model score.
- **Marker scope.** Four 0–5 dimensions (factual correctness, completeness, explanation/reasoning,
  instruction following), 20 marks per question. It rewards equivalent wording only where synonyms
  and numeric parsing are defined; it does not understand free-form scientific prose.
- **Verification level.** The isolated registry shows `metadata_ok` because the file was imported in
  place without a stored expected digest; the SHA-256 matches the verified production record and the
  live llama-server load is the runtime evidence.

## Claude generation (2026-12-11)

- No real Claude request has been made yet; only fake-SDK tests have run. The first real batch should be small (one document, low cap) so you can check quality and cost.
- Cost estimates are rough: thinking length varies. The cap is enforced per batch after each request, so one batch can overshoot it by at most one request.
- The topic map comes from chapter headings detected in the text. Documents without clear headings get page-range passages, and Claude assigns each question's topic.
- All 32 documents were recorded as permitted on the owner's instruction. The app cannot verify that permission.
