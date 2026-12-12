# Educational Workspace Regression Report (Phase 5)

Date: 2026-12-11
Installation: live local data directory (`data/`), schema version 5
Browser: headless Chrome over CDP (port 9223), production bundle served by the live backend
Evidence: `data/phase3-evidence/22-*.png` to `39-*.png`

This report records what was exercised against the **live educational workspace** after the
rename and platform transformation. No historical record was edited, no unreviewed output was
approved, and no marks were invented.

## Environment

| Item | Value |
|------|-------|
| Education workspace | `ws_d8f14a2618c141cba7fb` |
| Document Library | 32 documents: 30 pending review, 2 approved |
| Provenance permission on approved documents | `PERMISSION_GRANTED` |
| OCR capability | unavailable (`pytesseract` not installed) — shown as an explicit banner |
| Local model inference | blocked by the resource safety gate in this environment (see Limitations) |
| Benchmark suites already present | Mathematics v1 (published), QWEN smoke v1/v2 |

## Verified flows

### 1. Workspace access and metadata
- The Education Workspace loads by default and is visible in the workspace selector.
- Its documents, datasets, questions, benchmarks and experiment history are reachable.
- Workspace name/description editing was exercised earlier in Phase 4 on a separate
  workspace; the live education workspace metadata was not modified during this phase.

### 2. Document library and provenance
- Opened `4003-Physics-Section-Revision-guide (1).pdf`: 31 pages, extraction status
  `partial`, with the OCR-unavailable banner and classification history.
- Page 2 text was present; extraction is partial because the scanned pages need OCR.
- Permissions tab shows the unknown-use warning and the explicit adaptation/extraction
  flags. Approved documents were confirmed to carry `PERMISSION_GRANTED`.
- Unknown permission remains blocking: in the isolated instance a synthetic textbook with
  `UNKNOWN` provenance appeared in `/api/generation/sources` with `eligible: false` and was
  rejected by `/api/generation/textbook` with “Blocked by document permissions”.
  See `docs/RELEASE_READINESS_REPORT.md` (security section).

### 3. Dataset Studio (question bank)
- Statistics page reported 1,205 pending questions and 10 approved questions.
- Opened approved question `BIO-01`: reference answer present, 20-mark rubric with four
  5-mark criteria, status `APPROVED`.
- Independent verification panel reports “Not verified” for the approved question; the
  same-model verification case is explicitly marked as not independent. No verification
  was fabricated to make the screen look complete.

### 4. Benchmark Studio
- Mathematics benchmark v1 is published: 6 questions, 120 marks, split validation 2 /
  test 4, hidden test questions not rendered in the public view.
- Formal benchmarks reject non-approved questions. The backend returned
  `formal benchmarks accept APPROVED questions only` when a pending question was submitted.
- Created a clearly labelled **Phase 3 Regression Benchmark** (`bs_e85b08e0166242efa852`,
  version `bv_5809741ca47f4424ae1e`): formal suite, two approved questions, deterministic
  splits, published and frozen. This is a test artefact, not a curriculum change.

### 5. Generation workflows
- Textbook generation lists only eligible documents (approved, extracted, permission
  granted) and blocks sources whose OCR is unavailable.
- Exam answer generation lists the Heritage paper (378 questions) and available models.
  No answer batch was started, so no unreviewed answers were produced.
- Exam extraction correctly reports “No approved examination papers” in the current live
  state; this is the expected gate, not a failure.

### 6. Results, history and preservation
- Opened education experiment `exp_253b963ce2984dcda9cd` in Results/History: 6 responses,
  2 scored 0, 4 pending human review, 0 real-inference responses (dry-run/blocked run).
- Historical configuration, model labels and timestamps were read-only during inspection.
- No historical experiment, question, benchmark version or document record was altered.

## Not verified / blocked

| Item | Reason | Impact |
|------|--------|--------|
| Real local-model answer generation | One-resident-model resource gate rejected every candidate model at 7,400 MB total RAM; no bypass was attempted and no model was downloaded. | Generation quality on this machine remains unverified in the live workspace. The workflow and gates are verified. |
| OCR-dependent pages | `pytesseract` not installed. | Scanned pages remain partial; the UI states this rather than pretending extraction succeeded. |
| Full exam-answer batch | No approved exam paper and no runnable local model. | No answer records were created; the blocking reasons were inspected. |
| Multi-model comparison on real models | Only mock and blocked local models were available. | Covered as a documented limitation in the release report; multi-model behaviour was verified with the isolated fake provider instead. |

## Conclusion

The educational workspace remains intact and usable after the transformation. Access
control, provenance gating, extraction honesty, question review, formal benchmark rules and
historical experiment visibility all behaved as designed. The outstanding limitations are
environmental (no OCR, insufficient RAM for local inference), not regressions introduced by
the rename or stabilisation work.
