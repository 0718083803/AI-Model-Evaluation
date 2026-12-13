# Phase 7 Participant Readiness

Date: 2026-12-13
Status: **materials ready; no participant recruited, contacted or consented.**

## 1. Materials reviewed

| Material | Review result | Consistency with live application |
|---|---|---|
| `PHASE_6_GENERAL_PILOT_PROTOCOL.md` | Complete, ready to execute | Workspace, dataset, frozen version IDs and record counts match the live database |
| `PHASE_6_EDUCATION_PILOT_PROTOCOL.md` | Complete, ready to execute | Workspace, dataset, frozen version IDs and record counts match the live database |
| `PHASE_6_PARTICIPANT_GUIDE_GENERAL.md` | Clear, task-focused, does not reveal every click | Uses current labels **Dataset experiments**, **Response rows**, **Question rows** and **Save mark + review status** |
| `PHASE_6_PARTICIPANT_GUIDE_EDUCATION.md` | Clear, includes education-specific limits | Matches the eight-question synthetic science dataset and current review workflow |
| `PHASE_6_FEEDBACK_TEMPLATE.md` | Ready; collection status correctly blank | Contains no personal-data fields beyond a participant code |
| `PHASE_6_OBSERVATION_TEMPLATE.md` | Ready; collection status correctly blank | Task list matches both protocols; operator must fill the applicable task denominator |
| `PHASE_6_PILOT_SAFETY_AND_PARTICIPANT_PROTECTION.md` | Ready | Matches the live loopback, external-AI-off and single-operator architecture |

No material contradicts the application. Two minor operational notes are recorded rather than
treated as defects:

1. The dry-run model's full name is **Phase 3 Dry Run**. The guides describe it as the labelled
   dry-run model; the operator should let the participant identify it from the model list rather
   than pointing at it unless assistance is needed.
2. The observation template leaves the total task count blank because general and education
   sessions have different task lists. The operator records the applicable count.

## 2. Participant checklist

### A. Participant selection

- [ ] One general participant who did not develop or test Eval Lab.
- [ ] One education participant (teacher, tutor or education student).
- [ ] Neither participant has prior access to the prepared pilot results.
- [ ] Participants are able to give informed consent.

### B. Approvals

- [ ] For a minor: parent/guardian approval obtained.
- [ ] For a minor education participant: relevant school representative approval obtained.
- [ ] For adult school staff: the school's ordinary permission rules followed.
- [ ] Supervising adult confirmed for the whole session where required.
- [ ] Approval evidence stored outside the repository; no unnecessary personal details retained.

### C. Explanation and consent

- [ ] Purpose explained: usability/comprehension pilot, not a test of the participant.
- [ ] Voluntariness and the right to stop at any time explained.
- [ ] Pilot limitations explained: limited scope, dry-run model, lexical evaluators, no multi-user
      login, external AI off.
- [ ] Participant guide supplied and time allowed to read it.
- [ ] Consent to record task outcomes and feedback obtained.
- [ ] Permission for any paraphrased quote obtained separately.

### D. Data handling

- [ ] Synthetic prepared dataset only; no participant files.
- [ ] No names, contact details, student records, marks or school-confidential material collected.
- [ ] Participant code assigned (`G-___` or `E-___`).
- [ ] Feedback and observation records stored outside the repository.
- [ ] Deletion request procedure explained.

### E. Supervised access

- [ ] Application remains on loopback `127.0.0.1:8765`; no LAN, tunnel or public exposure.
- [ ] External AI confirmed disabled; judge not configured.
- [ ] No real model loaded; dry-run model used and clearly labelled.
- [ ] No RAM gate, Host guard, CSRF header or CSP disabled.
- [ ] Operator present and able to pause, stop and restore.
- [ ] Pre-session SQLite backup taken, hashed and integrity-checked.

### F. Completion and feedback

- [ ] Observation template completed during the session.
- [ ] Task completion, time, errors, assistance and confusion recorded.
- [ ] Feedback template completed with permission.
- [ ] Misleading interpretations of scores recorded as findings.
- [ ] Post-session backup taken, hashed and integrity-checked.
- [ ] Any removal request honoured and recorded without retaining the removed content.

### G. Session close-out

- [ ] No personal data left in the repository or exports.
- [ ] Session outcome marked completed or partial; no outcome invented.
- [ ] Follow-up defects logged only from observed evidence.
- [ ] Participant thanked and told how to withdraw feedback.

## 3. Readiness status

| Item | Status |
|---|---|
| Protocols | READY |
| Participant guides | READY |
| Feedback template | READY |
| Observation template | READY |
| Safety and protection document | READY |
| Pilot workspaces and frozen datasets | READY AND VERIFIED |
| Environment and backups | READY AND VERIFIED |
| Participant recruitment | **NOT STARTED** |
| Guardian/school approvals | **NOT OBTAINED** |
| General pilot session | **NOT YET COMPLETED** |
| Education pilot session | **NOT YET COMPLETED** |

No person was contacted, recruited or scheduled. Execution stops here until approved participants
are available and the developer explicitly authorises the sessions.
