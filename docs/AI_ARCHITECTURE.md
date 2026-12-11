# AI architecture

All model inference is local. No paid API, subscription or per-token charge is required. External judge APIs exist only for tutor evaluation, are opt-in, and are never used by Dataset Studio generation.

## Runtimes and providers

```
Dataset Studio / Evaluation ──> providers.get_provider(...)
                                 ├─ LlamaCppProvider ──> LoadedModelRegistry (one resident llama-server.exe, -np 1)
                                 ├─ OllamaProvider   ──> local Ollama (if the user runs one)
                                 ├─ OpenAICompatProvider (local endpoints; external only for judges)
                                 └─ MockProvider     (tests and dry runs; labelled "dry run" everywhere)
```

- `providers/base.py`: `chat(messages, *, cancel=Event, json_mode=bool)`. `ProviderCancelled` is not retried.
- `providers/llamacpp.py`: starts and stops `tools/llama.cpp/llama-server.exe` and keeps one model resident. Errors include the exit code and log tail. `is_loaded()` avoids reloads.
- `modellab/resources.py`: a conservative gate runs before every model start (see the report). `ResourceBlocked` is raised instead of starting a model that could destabilise the computer. The gate never stops other people's processes.
- `modellab/service.py`: GGUF registration, metadata, SHA-256, downloads, `models.repair_download`.

## Generation pipeline

```
Document (permission check: check_benchmark_use)
  └─ plan_passages (chapter-aware, page/paragraph refs)        [textbook]
  └─ extracted exam questions + answer_gate                    [exam]
       └─ GenerationBatch ─ GenerationChunk × N  (persistent, job "dataset.batch_run", resource_key "inference")
            └─ prompt (tb-gen-v2 / exam-ans-v2 / verify-v1, JSON mode)
                 └─ Stage A structural ─ Stage B deterministic ─ Question/ReferenceAnswer/Rubric (DRAFT/PENDING_REVIEW)
                      └─ optional verification batch (Stage C, independence recorded)
                           └─ human review (Stage D) ─ only APPROVED → benchmark suites → frozen versions
```

Every generated record stores: model id, label, file SHA-256, prompt version, full generation settings, batch id, source passage reference and record label (`SYNTHETIC_BENCHMARK_QUESTION` / `SOURCE_EXAM_QUESTION`).

## Rules enforced in code

- No syllabus objective is invented: `learning_objective` stays empty for generated questions.
- Textbook copies are rejected: ≥60% verbatim 8-gram overlap.
- Exam answers: printed marks are used as-is. Missing marks are never invented (rubric marks stay 0 and the question is flagged `MARKS_NOT_PRINTED`). A missing visual blocks generation (`NEEDS_SOURCE_VISUAL_REVIEW`). Incomplete questions are skipped. Low confidence → `ANSWER_UNCERTAIN`. Answers are never marked official.
- A verifier using the same model or file is recorded as **not independent**.
