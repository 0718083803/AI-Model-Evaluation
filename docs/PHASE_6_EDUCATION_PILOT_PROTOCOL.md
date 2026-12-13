# Phase 6 Education User Pilot Protocol

Date: 2026-12-12
Status: **protocol prepared; not executed**
Participant quota: one education participant (teacher, tutor or education student)

## 1. Objective

Find out whether an education user can understand the workspace/dataset/experiment model, judge
whether the prepared science questions and reference answers are usable, interpret evaluator output
honestly, and identify where a lexical score would mislead a learner or teacher.

This pilot does not evaluate the participant and does not measure student learning.

## 2. Participant criteria and approvals

- One participant with an education interest: a teacher, tutor, or an education student.
- If the participant is a minor, a parent/guardian **and** the relevant school representative must
  approve; a supervising adult must be present. Follow the school's policy on participation and
  data.
- Adult school staff participation still requires the school's ordinary permission for staff
  activity if the session occurs on school time or premises.
- Informed consent is required. Participation is voluntary and can stop at any time without giving a
  reason.

## 3. Education data rule

Only the prepared, permission-cleared synthetic dataset is used. Do **not** use:

- student names, marks, work, messages or other personal data;
- past-paper text, textbook scans or question banks without written permission;
- school-confidential material or anything under an uncertain licence.

If the participant wants to discuss a real classroom example, they must describe it without
identifying a student or reproducing protected material, and the operator records only the
permission-cleared summary.

## 4. Environment and supervision

- One operator present, able to stop and restore.
- Loopback-only application at `http://127.0.0.1:8765`; external AI disabled; judge not configured.
- Dry-run model is used and is labelled as such. No RAM gate is bypassed and no model is downloaded.
- The participant does not receive shell access and is not asked to install software.

## 5. Prepared data

- Workspace: **Phase 6 Education Pilot** — `ws_a8e0edc5e7a1454f8d76`
- Dataset: **Phase 6 Education Pilot Science** — `ds_c9f6697201b94ca0b806`
- Frozen version: `dsv_e2876c7cc727472fa230` (8 records; train 5, dev 1, test 2)
- Source file: `data/phase6-evidence/education_pilot.csv`
- SHA-256: `fa97fd80dd73b5935f30539358f704370949488fa3294c5bf5f4e2649fa0d8e4`
- Content: eight original lower-secondary Biology, Chemistry, Physics and Mathematics questions with
  short reference answers. No textbook, past-paper or student material.

## 6. Session outline (60–75 minutes)

| Stage | Minutes | What happens |
|---|---:|---|
| Welcome, approvals and consent | 5 | Purpose, voluntariness, data rules, right to stop |
| Briefing | 5 | Local evaluation workflow; scores are evidence, not a verdict on teaching |
| Task 1 — orient | 5 | Find the education workspace and prepared dataset |
| Task 2 — inspect questions | 10 | Read the 8 questions and references; say whether wording and answers are usable |
| Task 3 — run experiment | 15 | Run the frozen version with the labelled dry-run model |
| Task 4 — interpret | 10 | Explain response rows, question rows, coverage and lexical limits |
| Task 5 — review | 10 | Mark one answer and save review status together; explain why a paraphrase may fail |
| Task 6 — export and debrief | 5–10 | Export evidence; discuss one benefit and one risk for classroom use |
| Feedback | 5–10 | Complete feedback template; operator records observations |

## 7. Task success criteria

1. Opens the education workspace and the prepared frozen dataset.
2. Reads the questions and references and gives a usable/not-usable judgement with a reason.
3. Runs an experiment without bypassing the model or safety gates.
4. Correctly interprets the dry-run label and does not present the result as real student evidence.
5. Distinguishes response rows from question rows and reads coverage.
6. Explains that `normalized_match` can reject a correct paraphrase and that `contains` can accept a
   contradiction.
7. Completes a human mark plus review status.
8. States at least one appropriate classroom use and one limitation or risk.

## 8. Safety and wellbeing

- The participant is not asked to reveal their own school's results, student data or private
  curriculum material.
- No question is used to assess the participant's professional competence.
- The participant may skip any question or stop the session.
- If a minor, the supervising adult stays for the whole session and can stop it.
- If the participant becomes uncomfortable, stop, preserve data, and record only the stop reason.

## 9. Records and retention

- Record task completion, time, errors, assistance and comprehension in the observation template.
- Record feedback with permission; paraphrase and remove identifying details.
- Do not record names, school names, student data or contact details in the repository.
- Backups taken before and after; verified and retained outside the repository.
- The participant may request removal of their feedback; honour it and note the removal without
  retaining the content.

## 10. Analysis and reporting

Report separately:

- whether the prepared questions were judged usable and why;
- workflow task outcomes and comprehension;
- any place where a lexical evaluator would mislead a teacher;
- the participant's stated risks and benefits.

Do not claim that the dataset is curriculum-aligned, that scores reflect learning, or that one
education user validates classroom use.

## 11. Execution status

No education participant and no guardian/school approval have been obtained. This protocol is
complete, but the education pilot is **not yet executed**.
