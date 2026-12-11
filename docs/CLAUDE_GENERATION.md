# Generating questions and answers with Claude

Added 2026-12-11. One paid model, **Claude Opus 5.5** (`claude-opus-5-5`), can generate questions and answers from your documents. Local models still work as before.

## What it does
- **Textbooks and notes → new questions.** Each document is split into passages along its chapter headings, and the chapter list (the topic map) is built on your computer. Each passage, with its page/paragraph reference, goes to Claude, which writes original questions with a topic, a reference answer and a marking rubric. These are labelled `SYNTHETIC_BENCHMARK_QUESTION`.
- **Exam papers → proposed answers.** Questions are extracted locally, as before, with printed marks kept. Claude proposes worked answers and marking guides. Questions that depend on a missing figure are skipped, and missing marks are never invented.
- **All documents** (Dataset Studio → All documents) creates one batch per document. *Plan & estimate* shows the cost per document and the total before anything is sent. *Start all planned batches* then runs them one after another.

## Setup (once)
1. Restart Nexora Eval Lab so it loads the new code.
2. Settings → AI providers → **Add provider**. Kind: *Claude (Anthropic API, paid)*. Model: `claude-opus-5-5`. Effort: `medium` (raise it for harder subjects). Paste your API key from console.anthropic.com. It is stored in the Windows secret store, never in the database.
3. Settings → turn on **External AI**, then Save.
4. Press **Test** next to the provider.

## Cost control
- List price: $4 per million input tokens and $20 per million output tokens. Adaptive thinking adds output tokens.
- Every batch shows a **low–high estimate** before it starts. The actual cost of each request is recorded from Anthropic's reported usage and shown on the batch.
- **Spending cap** (default $5 per batch when Claude is selected): the batch pauses once the recorded cost reaches the cap. Raise the cap and Resume to continue.
- Selecting Claude switches to 8,000-character passages with 4 questions each. That means fewer, larger requests and less repeated prompt overhead.

## Permissions
On the owner's instruction (2026-12-11), all 32 library documents were recorded as `PERMISSION_GRANTED`, with extraction, adaptation and external processing permitted. Each record's note says so. A backup of the database taken just before the change is in `data/backups/`. Redistribution was not recorded as permitted. Sending is still blocked unless the External AI switch is on and the document's record permits external processing.

## Approval
Claude's output is a **draft**. It is much more accurate than the local 0.5B model, but it can still be wrong, and it doesn't know ZIMSEC marking conventions. Only questions a human approves in the review view can enter a published benchmark. Answer keys are never marked official.

## Tests
`backend/tests/test_claude_provider.py` uses a fake SDK client, so no paid calls are made. It covers: request shape (no sampling parameters; effort set; refusal fallback enabled), cost calculation, refusal / truncation / cancellation, the external-AI gates, and the spending cap. **No real Claude request has been made yet.** That needs your API key.
