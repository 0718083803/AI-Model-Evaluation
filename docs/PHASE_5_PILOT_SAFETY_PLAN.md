# Phase 5 Pilot Safety Plan

Date: 2026-12-12
Scope: controlled internal pilot of Eval Lab on one Windows workstation
Pilot type: **internal operator simulation**, not an external human pilot

## 1. Non-negotiable rules

The following rules were adopted for the entire phase:

- Do not overwrite, revert, delete or interfere with concurrent work.
- Preserve all existing user data and historical experiments.
- Do not commit or push unless explicitly instructed. **Nothing was committed or pushed in Phase 5.**
- Do not silently alter production data.
- Do not download models, install system dependencies or make expensive external API calls without
  explicit approval. **None were made.**
- Do not bypass memory, resource, security or consent restrictions.
- Do not kill unknown processes.
- Do not claim that an untested capability works.
- Use additive changes wherever possible.
- Do not perform destructive testing against the real pilot database.
- Do not use educational material with uncertain permissions to generate derivative datasets or
  benchmark answers.
- Do not recommend public production launch or multi-user deployment without separate evidence and
  appropriate architecture.

## 2. Roles and authorisation

| Role | Who | Authority |
|---|---|---|
| Pilot operator | The session operator/agent executing the prompt | Run the additive pilot workflow, inspect results |
| Internal reviewer simulation | The same operator, explicitly labelled | Exercise human marking/override mechanics; **not independent validation** |
| External participant | None | Not available in this phase |
| Data owner | The workstation owner | Existing data remains theirs; pilot data is additive |

No external person, student, teacher or examiner participated. The "human review" evidence is an
internal simulation of the mechanics and must not be presented as external human validation.

## 3. Data-safety design

1. A verified pre-change backup was created before the backend restart.
2. The pilot used two new workspaces; it did not add experimental records to the default education
   workspace or to historical benchmark experiments.
3. Datasets were imported as new datasets, frozen as new versions, and experimented on; no existing
   dataset version was edited.
4. Completed experiment results were not overwritten. Re-evaluation and human marking append
   evidence.
5. Destructive-path testing was performed with synthetic failure probes and an isolated restore copy,
   not by corrupting the live database.
6. One empty dataset created by a fully rejected import probe was deleted by its ID. It contained no
   records and no experiment references. No other pilot-created record was deleted.
7. A post-pilot backup was created and integrity-checked.
8. Existing documents, questions, suites, benchmarks and historical experiments were counted before
   and after; no count or row was lost.

## 4. Data and permission rules

- All pilot datasets were authored for this phase: public-domain general facts, original Biology
  questions, one trivial failure-path question and one trivial spot-check question.
- No third-party examination paper, textbook, scan or uncertain-permission educational material was
  used to create a derivative dataset or benchmark answer.
- No personally identifiable information, student work, credentials or private documents were
  included.
- Source files and imported snapshots are recorded with byte size and SHA-256 in
  `PHASE_5_DATASET_REGISTER.md`.
- The default education workspace's 32 documents were left untouched. Document scanning was not
  used to build pilot data.

## 5. External-system and resource controls

| Control | Pilot behaviour |
|---|---|
| External AI master switch | **Off**; verified before testing |
| External model test | Refused with HTTP 400 and no network call |
| External provider probe | Temporary provider/model used only to test classification and consent, then deleted |
| Model downloads | None |
| System dependency installs | None |
| Internet discovery | Hugging Face discovery was enabled in settings but no discovery/download action was taken |
| Local model | Only an already-installed SmolLM2 135M GGUF was loaded, for one short question |
| Resource gate | Not bypassed; the application decided whether the model fit |
| Concurrent processes | No unknown process was killed; only the two known application PIDs were restarted |
| Expensive API calls | None |

The local inference spot check used the installed model and the application's normal resource gate.
It produced one response in 331.8 ms (TTFT 255.4 ms), recorded `real_inference: true`, provider
`llamacpp_server`, context 4096, and did not use external AI.

## 6. Stop conditions

The operator would have stopped the pilot and preserved evidence if any of the following occurred:

- database integrity failure, foreign-key violations or unexpected row loss;
- an external request while the external switch was off;
- a gate bypass or an unapproved model download/installation;
- a workspace-isolation failure exposing another workspace's data;
- an unrecoverable application or model-process failure;
- a security header or CSRF/Host guard regression;
- a participant (if one had existed) withdrawing consent.

No stop condition was triggered. The only unexpected results were harness expectation errors and
UX/metrics observations, recorded in `PHASE_5_ISSUE_REGISTER.md`.

## 7. Rollback plan

If rollback had been required:

1. Stop only the known Eval Lab application process tree.
2. Preserve the current database and logs; do not overwrite them.
3. Restore the pre-change backup to a **new** database file or an isolated data directory.
4. Start the application with `EVAL_DATA_DIR` pointing at the restored copy.
5. Verify health, schema, counts and representative records before switching over.
6. Keep the failed copy for diagnosis.

The restore rehearsal on port 8799 demonstrated steps 3–5 with the pre-change backup. No rollback
was needed.

## 8. Privacy and reporting

- The pilot report separates measured facts from interpretation.
- Internal review is labelled as simulation, never as independent human validation.
- No secrets are included in this document or the evidence JSON.
- The pilot evidence contains no real student data.
- Public release or multi-user deployment is explicitly out of scope.

## 9. Sign-off

Internal pilot operator: completed the additive workflow and verified the evidence.
External validation: **not performed**.
Safety conclusion: no data loss, no external transmission, no gate bypass, no destructive test
against the live database, and no unrelated process interference.
