# Free model integration — report

Date: 2026-12-11. This covers the milestone "Free model integration and dataset generation". It follows the audit in [FREE_MODEL_INTEGRATION_AUDIT.md](FREE_MODEL_INTEGRATION_AUDIT.md).

## Status at a glance

| Item | Status |
|---|---|
| Paid APIs / cloud providers added | **None.** All generation runs on local llama.cpp (`llama-server`) or Ollama. |
| New runtimes installed | **None.** Reuses the bundled `tools/llama.cpp/llama-server.exe`. |
| Qwen2.5-0.5B-Instruct Q4_K_M download | ✅ Completed by repairing the existing file in place (no second copy). SHA-256 verified. |
| Qwen metadata / runtime compatibility | ✅ GGUF metadata read: `qwen2` architecture, which llama.cpp supports. Chat template present. |
| **Mock test passed** | ✅ 114 backend tests passed, 1 skipped (27 in `test_free_models.py`). 8 frontend tests passed. |
| **Real local inference passed** | ✅ **Runtime and pipeline: yes** (2026-12-11 09:46): load/prompt, JSON mode, cancellation, a textbook batch and an exam-answer batch all ran on real Qwen output. ❌ **Usable content: no.** Qwen2.5-0.5B produced no acceptable textbook questions and no validation-clean exam answers. See "Real inference" below. |
| **Human academic review completed** | ❌ No. No generated question has been reviewed by a teacher. |
| Gemma 3 1B | Investigated, **not downloaded** (insufficient free RAM). |

## Models

| Model | Licence | File | Size | Est. RAM at 4k ctx | Compatibility | State |
|---|---|---|---|---|---|---|
| Qwen2.5-0.5B-Instruct Q4_K_M (`Qwen/Qwen2.5-0.5B-Instruct-GGUF`) | Apache-2.0 | `data/models/Qwen__Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf` | 491,400,032 B (469 MB) | ~867 MB (+ safety margin) | qwen2, ctx 32,768 (GGUF), 630M params, chat template | Installed; real inference run (see below) |
| Gemma 3 1B IT Q4_K_M (`ggml-org/gemma-3-1b-it-GGUF`) | Gemma Terms of Use (not gated) | — | 806,058,240 B | ~1,196 MB | gemma3, ctx 32,768, ~1.0B params | Not downloaded |
| Gemma 3 1B IT Q8_0 | Gemma Terms of Use | — | 1,069,306,368 B | ~1,472 MB | as above | Not downloaded |
| SmolLM2-135M-Instruct Q4_K_M | Apache-2.0 | already installed by the user | — | small | verified earlier (`test_prompt_ok`) | User's model; currently loaded in the user's app |

Other candidates (Qwen2.5-1.5B, SmolLM2-1.7B, Llama-3.2-1B) can be assessed from **Dataset Studio → `GET /api/generation/catalogue`**. It reads Hugging Face metadata only and downloads nothing.

**Gemma 3 1B recommendation:** don't download it on this computer yet. It would be useful as an *independent verifier* because it comes from a different model family than Qwen. Running it needs about 1.2 GB of free RAM plus the safety margin (≈1.8 GB in total), and this computer had 0.4–0.8 GB free at every check. Disk is not the constraint (4.4 GB free; the download check keeps a 1 GB margin). Consider it once ≥1.8 GB RAM is regularly free. Downloads always need your explicit approval in Model Downloads.

## Qwen download repair

Two download jobs had run at the same time and appended to the same `.part` file. The checksum did not match, so the result was quarantined (details in the audit). `models.repair_download` (and the one-off `scripts/repair_qwen_download.py`) fixed the file in place:

- 4 MB blocks were re-fetched with HTTP Range from offset 134,217,728. Only the 12 blocks that differed (50 MB) were rewritten. 83.9 MB were fetched in total.
- The full-file SHA-256 now matches the expected value `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`. The file is registered as `mdl_847660da58ad44ef8cf7`.
- If the repair cannot verify the file, it falls back to offset 0 and re-quarantines the file. It never marks an unverified file as good.

Duplicate download/repair jobs for the same target are now refused.

## Real inference

`scripts/real_inference_check.py` runs the real end-to-end check in an **isolated data directory** (`data/real_inference_check`), so your database is not touched. It checks: model file and hash → resource gate → load + test prompt → JSON mode → cancellation → textbook batch on self-written passages (recorded as `ORIGINAL_USER_CREATED`) → exam answers on a self-written practice paper (marked "not an official examination") → generation comparison. Results go to `docs/real_inference_results.json`.

First attempt (00:53): refused by the resource gate (≈0.6 GB free, SmolLM2 server running). No model process was started.

After you unloaded SmolLM2, your restarted app loaded Qwen in its own `llama-server` (pid 23504, port 64640, ctx 4096, `-np 1`). Starting a second copy would have broken the one-model-process rule. So the script got a `--use-running-server URL` mode: it checks that the server is local and that it is serving **the same verified file**, then sends requests to it without starting anything. Final run, 2026-12-11 09:46:

```
backend\.venv\Scripts\python.exe scripts\real_inference_check.py --use-running-server http://127.0.0.1:64640
```

| Check | Result |
|---|---|
| Test prompt | ✅ coherent 2-sentence answer; TTFT ≈0.6–0.8 s; 1.5–1.7 s total; 25–35 tok/s |
| JSON mode | ✅ valid JSON. The content was wrong: it gave the capital of Zimbabwe as "Helowo". |
| Cancellation | ✅ stopped 1.0 s after cancel; server still healthy |
| Exam answers (5 questions on a self-written practice paper) | ✅ pipeline: 4 drafted, 1 correctly **blocked** (needs Figure 3.1), JSON validity 100%, ~10 s and ~40 tok/s per question. ❌ quality: 0/4 validation-clean. Rubrics never matched the printed marks, and every answer was flagged `ANSWER_UNCERTAIN`. 15 m/s and xylem were correct. The definition of transpiration was partly wrong (it mentions water being used for photosynthesis), and the two conditions given for faster transpiration were wrong. One run said "phloem". |
| Textbook questions (2 passages of self-written notes) | ✅ pipeline ran · ❌ 0 accepted. Over four prompt variants the model: copied the template placeholders ("easy\|medium\|hard", "the full model answer"), left the fields empty, or copied the format example word for word. All of these were caught and rejected by the new checks. |
| Resource use | Server RSS 390–515 MB; free system RAM 0.7–0.9 GB throughout; no instability |

What the real runs changed in the code:
- Prompts are now `tb-gen-v3` (one worked example on an unrelated topic) and `exam-ans-v3` (a JSON skeleton with empty values to fill, plus key descriptions).
- A new Stage-A check, `placeholder_text`, rejects echoed template values.
- A question that copies the prompt's example is rejected (`copied_example`).
- An invalid difficulty is replaced by the planned difficulty, with a warning.
- Answers that come back as a list are joined into one string; nothing is invented.
- `reference_answer` falls back to `final_answer` *before* schema validation. Previously the order was wrong, and real answers were rejected.

**Conclusion:** the free-model pipeline works on this computer and fails safely. Qwen2.5-0.5B is **not good enough** to generate a dataset on its own: it gets simple recall and arithmetic right, and much else wrong. Treat its output as rough drafts for teachers, or use a larger model (Qwen2.5-1.5B Q4_K_M, ≈1.1 GB file) once ≈2 GB of RAM can be kept free. Nothing it produced should be approved without a teacher checking it.

## What was built

- **Resource management** (`modellab/resources.py`): conservative RAM estimate (weights + KV cache + 350 MB). The margin is max(512 MB, 7% of RAM). The app refuses to start a model if another model runtime is running, if the model would need more than 60% of RAM, or if free RAM is below estimate + margin. Downloads need size + 1 GB of free disk. Only one model process runs at a time. The model can be unloaded after each batch.
- **Providers**: cooperative cancellation (`ProviderCancelled`), JSON mode (`response_format` / Ollama `format`), llama-server exit code and log tail in errors, `-np 1`.
- **Batch engine** (`dataset/batches.py`): passages are planned on chapter boundaries, with page/paragraph references. Each passage or question is a stored chunk, saved and committed as it finishes. Batches can be paused, resumed, cancelled and recovered after a crash. Retries cover failed chunks only. Duplicates are skipped by content hash. Failed chunks keep the raw output, metrics and problems. The batch stops if llama-server dies. Settings are stored with every batch and every generated record.
- **Workflows**: textbook → `SYNTHETIC_BENCHMARK_QUESTION`. Exam → `SOURCE_EXAM_QUESTION` plus a proposed answer and rubric. An independent verification batch can follow either.
- **Permissions** (`check_benchmark_use`): adaptation and extraction are blocked for `UNKNOWN`/`PENDING`. `PUBLIC_DOWNLOAD_ONLY`, `RESTRICTED` and `PERMISSION_GRANTED` need the specific use to be explicitly recorded as permitted. Processing never changes a permission record.
- **QC**: A structural checks (schema, required fields, marks, options) · B deterministic academic checks (arithmetic, units, verbatim copy ≥60% rejected, grounding ratio, visuals, uncertainty, printed marks) · C independent verification (a run is marked non-independent when the same model or file is used; agreement is not treated as proof) · D human review (only approved questions can enter a published benchmark).
- **Benchmarks**: category (synthetic textbook / exam paper / mixed). Near-duplicates are grouped into the same split so they cannot leak across splits. Publishing re-checks permissions and leakage. Snapshots carry labels and provenance.
- **Generation model comparison** (`/api/generation/comparison`): completion, JSON validity, structural validity, validation-clean rate, human approval, verifier agreement, latency, tokens/s and peak RAM. It is separate from tutor evaluation.
- **UI** (Dataset Studio): new tabs for Exam answers, From textbooks, Batches and Model comparison. The model picker shows a live resource assessment. The textbook tab has an extraction preview with page quality. The batch view shows per-chunk status, metrics and problems, with Resume / Retry failed only / Pause / Cancel. The review view adds the record label, verification results, source permission, and "Visual checked & transcribed" / "Answer checked" decisions.

## Behaviour changes you should know about

- The 378 questions extracted earlier from documents with **UNKNOWN** permission can no longer have answers generated or be added to benchmarks until a permission is recorded for their source documents. This is intentional: processing a document does not clear its permissions.
- The old single-shot "generate from textbook" and "generate references" jobs were replaced by batches. The old API routes still work and now create batches.
- Database migration 2 adds columns and tables only. It runs with an automatic backup the first time the **updated** app starts. Your currently running app is still on the old code and needs a restart.

## Outstanding

1. A stronger local model for textbook generation (0.5B failed in real runs); needs more free RAM and your download approval.
2. A teacher reviews a sample of generated questions and answers. Nothing should be published before that.
3. Download a second model family (e.g. Gemma 3 1B) for genuinely independent verification, once memory allows and you approve.
4. Visual content (diagrams/tables) is still not extracted. Such questions are flagged rather than answered.
