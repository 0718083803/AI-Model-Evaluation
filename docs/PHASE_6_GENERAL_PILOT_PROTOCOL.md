# Phase 6 General User Pilot Protocol

Date: 2026-12-12
Status: **protocol prepared; not executed**
Participant quota: one general-purpose participant (adult, or a minor with guardian approval)

## 1. Objective

Find out whether an independent general user can, with a short briefing, import a small dataset,
freeze a version, run a dry-run experiment, interpret the results honestly, complete a human review
and export evidence — and can recognise the application's stated limitations.

This is a usability and comprehension pilot, not a benchmark of model quality. Completing the
workflow will not by itself justify a production release.

## 2. Participant criteria

- One participant who has not developed or tested Eval Lab.
- Comfortable using a web browser; no data-science background required.
- Able to give informed consent. If the participant is a minor, a parent, guardian or school
  representative must approve participation and supervision must be present.
- No personal or confidential information is required. The participant uses the prepared synthetic
  dataset, not their own files.

## 3. Environment and supervision

- One operator present throughout, able to pause, stop and restore.
- Application at `http://127.0.0.1:8765` on the operator's computer, loopback only.
- External AI disabled. Judge not configured. No model loaded; the workflow uses the clearly
  labelled dry-run model.
- The participant does not receive shell/administrator access and is not asked to install anything.
- The operator does not take over the mouse or keyboard unless the participant asks for help or a
  stop condition occurs.

## 4. Prepared data

- Workspace: **Phase 6 General Pilot** — `ws_63ef844f4cc847dea424`
- Dataset: **Phase 6 General Pilot QA** — `ds_d18047f4e30241d982d1`
- Frozen version: `dsv_1c1373d5f54b458f8c57` (10 records; train 6, dev 2, test 2)
- Source file: `data/phase6-evidence/general_pilot.csv`
- SHA-256: `a9c125a315d29749b223929ebd225af7bfd2ab4a5fd6769bdeb22384461490a5`
- Content: ten original/common-knowledge questions with short reference answers. No personal data,
  no third-party question bank.

## 5. Session outline (60–75 minutes)

| Stage | Minutes | What happens |
|---|---:|---|
| Welcome and consent | 5 | Purpose, voluntariness, data collection, right to stop |
| Briefing | 5 | What Eval Lab does; it is a limited pilot, not a finished product; evaluator limits |
| Task 1 — orient | 5 | Find the workspace selector, Dashboard, Datasets |
| Task 2 — inspect dataset | 10 | Open the frozen dataset from a link, inspect records and version |
| Task 3 — run experiment | 15 | Create a dry-run experiment on the frozen version; start it; wait or observe progress |
| Task 4 — interpret results | 10 | Explain response rows vs question rows, coverage, failures and dry-run labelling |
| Task 5 — human review | 10 | Open a response, save a mark and review status together, confirm queue behaviour |
| Task 6 — export and limitations | 5 | Export one format; explain two limitations they noticed |
| Debrief and feedback | 5–10 | Complete feedback template; operator records observations |

## 6. Task success criteria

All of the following must be observed without developer intervention:

1. Locates the correct workspace and the prepared dataset.
2. Explains that the version is frozen and why experiments require a frozen version.
3. Creates an experiment on the frozen version and starts it.
4. Correctly distinguishes response rows (model × record × repeat) from question rows.
5. Recognises the dry-run label and does not describe the output as real model performance.
6. Completes a human mark plus review status and confirms the item leaves the pending queue.
7. Exports evidence and can say what the score does and does not prove.
8. States at least one real limitation (for example lexical matching, no semantic judge, no
   multi-user login).

Partial success is recorded as partial. The operator does not coach silently and does not mark a
task successful on the participant's behalf.

## 7. Metrics and records

- Task completion: yes / partial / no, per task.
- Time to complete each task.
- Errors and recovery attempts.
- Assistance required (none / hint / demonstration).
- Comprehension answers in the participant's own words.
- Quotes only with permission; otherwise paraphrase and remove identifying details.
- Feedback template and observation template completed after the session.

No audio/video recording is required. If the participant agrees to notes, only task-relevant notes
are kept. No names, contact details, student records or other unnecessary personal data are stored
in the repository.

## 8. Stop conditions

Pause or stop immediately if the participant:

- asks to stop;
- appears distressed or uncomfortable;
- is asked for personal or confidential information by the interface;
- encounters unexpected external transmission or data loss;
- reaches a security or permission prompt that the operator cannot explain safely.

On stop: preserve the current data, do not delete the participant's work without asking, record the
reason in the observation template, and restore from the pre-session backup if the application state
is uncertain.

## 9. Data handling and retention

- Use the prepared synthetic dataset only.
- External AI stays off. No screen content leaves the computer.
- Backups are taken before and after the session; both are verified.
- The participant may request deletion of their feedback; record the request and remove it.
- Do not publish the participant's identity or any unnecessary personal information.
- The session is not "external validation completed" until the feedback and observation records are
  actually collected from a real participant.

## 10. Analysis and reporting

Report per-task completion, time, errors, assistance and comprehension, then the participant's
feedback verbatim or paraphrased with permission. Separate observation from interpretation. If the
participant cannot complete a task, report that as a finding, not as a training failure. Do not
generalise from one participant.

## 11. Execution status

No participant has been recruited, consented or observed. This protocol is complete, but the
general-user pilot is **not yet executed**.
