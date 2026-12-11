# Dataset Studio guide

Dataset Studio turns your documents into benchmark questions with free local models (everything stays on this computer) or with Claude Opus 5.5 (paid; passages are sent to Anthropic). See [CLAUDE_GENERATION.md](CLAUDE_GENERATION.md).

## Before you start

1. **Record permissions** for each source document in the Document Library. Generation is blocked when permission is `UNKNOWN`. "Publicly downloadable" is not permission: for `PUBLIC_DOWNLOAD_ONLY`, `RESTRICTED` and `PERMISSION_GRANTED`, tick the specific use (adaptation for textbooks, extraction for exam papers).
2. **Install a model** in Model Laboratory (for example Qwen2.5-0.5B-Instruct Q4_K_M) and run its test prompt.
3. **Free memory.** The model picker shows estimated RAM, the safety margin and free RAM. If it says "Will not start", close programs or unload other models.

## Tabs

- **Questions & review**: filter, select and review questions. "Propose answers & rubrics" runs a batch on the selected questions. The review view shows the record label, source permission, verification results and the source page text. It also has the decisions *Visual checked & transcribed* and *Answer checked* (both require a comment).
- **From examination papers**: deterministic extraction (no model).
- **Exam answers (local model)**: proposes worked answers and marking guides for one paper's extracted questions. Questions with missing visuals or incomplete text are skipped and flagged.
- **From textbooks (local model)**: choose pages, chapter or keyword. **Preview extraction** shows the passages and their text quality before any model runs. Then create the batch.
- **All documents**: one batch per document across the library, with a cost estimate before anything starts.
- **Batches**: progress, per-passage status, metrics and problems. *Resume* continues a paused or interrupted batch, *Retry failed only* reruns failures, *Pause* stops after the current item, *Cancel* stops immediately. Batches pause after "Items per run" items.
- **Model comparison**: how well each model performed at dataset generation. This is not a tutor-quality ranking.

## Labels and flags

| Label / flag | Meaning |
|---|---|
| `SYNTHETIC_BENCHMARK_QUESTION` | Original question written from a textbook. Not an official exam question. |
| `SOURCE_EXAM_QUESTION` | Question extracted from a real paper. Any answer is a proposal, not an official scheme. |
| `NEEDS_SOURCE_VISUAL_REVIEW` | Depends on a diagram/table that the text does not contain. |
| `ANSWER_UNCERTAIN` | The model was unsure or information was missing. Check carefully. |
| `MARKS_NOT_PRINTED` | The paper does not print the marks. Set them yourself; they are never invented. |

Only **Approved** questions can enter a published benchmark.

## Export and import (added 2026-12-11)
- **Export**: Questions & review → *Export (current filters)*: CSV (opens in Excel), JSONL or JSON. Each row has the question, latest reference answer, rubric, record label, review status, source document/pages and permission status. API: `GET /api/questions/export/{csv|jsonl|json}?status=&subject=&origin=&record_label=&document_id=`.
- **Import**: Dataset Studio → *Import*. Paste or load JSON/JSONL written elsewhere (by a teacher, or by Claude in a Claude Code session). Imported questions are drafts (`PENDING_REVIEW`) and never auto-approved. Items are skipped if they're duplicates, copy the source text verbatim, or come from a source without adaptation permission. API: `POST /api/questions/import-json`.
- **Claude-authored sets** live in `datasets/claude_authored/`. The first is `agriculture_form2_pilot.json`: 28 questions from Form 2 Agriculture Notes, pp. 1–11, already imported for review.
