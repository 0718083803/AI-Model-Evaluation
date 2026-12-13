# Phase 6 Participant Guide — Education User

This guide is for a teacher, tutor or education student taking part in a supervised pilot. The
purpose is to learn whether the workflow and its labels make sense in an education setting. You are
not being assessed.

## Before you start

- The application runs only on this computer at `http://127.0.0.1:8765`.
- It is a limited pilot, not a finished product or an official curriculum tool.
- The questions are original synthetic examples. No student data, textbook scan, past paper or
  confidential school material is used.
- External AI is switched off; nothing is sent to an external service.
- Participation is voluntary. You may skip a question or stop at any time.
- If you are under 18, a parent/guardian and the relevant school representative must approve, and a
  supervising adult must be present. Adult staff must follow their school's normal permission rules.

## What Eval Lab does

It runs the same set of questions against language models and stores each answer with its evaluation
evidence. A score describes those stored answers under a chosen rule. It is not a judgement about
teaching quality, and it is not a student assessment.

## Your tasks

1. **Find the workspace.** Use the selector at the top-left to choose **Phase 6 Education Pilot**.
2. **Open the dataset.** Go to **Datasets** and open **Phase 6 Education Pilot Science**. It has eight
   Biology, Chemistry, Physics and Mathematics questions.
3. **Read the questions and references.** Say whether the wording and short answers are usable for a
   lower-secondary learner, and why. Note anything ambiguous.
4. **Run an experiment.** Go to **Dataset experiments → New experiment**, choose the frozen version
   and the labelled dry-run model, and start it.
5. **Interpret the result.** Open the experiment and find **Response rows**, **Question rows**,
   coverage and the dry-run label. Explain why there can be more response rows than questions.
6. **Check a paraphrase.** Look at a response whose wording differs from the reference. Decide
   whether the evaluator's result is fair, and say what a teacher would need to do.
7. **Review one answer.** In **Human Review**, enter a mark and use **Save mark + review status**
   together. Confirm the item leaves the pending queue.
8. **Export and discuss.** Export one format. Name one suitable classroom use and one risk or
   limitation.

## What the score does and does not mean

- `normalized_match` ignores case, punctuation and extra spaces, but **not** different wording. A
  correct paraphrase can be marked incorrect.
- `contains` can accept a contradictory sentence if it still contains the reference phrase.
- The dry-run model does not perform real inference. Do not treat its output as evidence about a
  real model or about learners.
- Coverage and unscored counts matter: missing evidence is not zero.
- There is no multi-user login or student data isolation. Do not enter student information.

## Privacy and records

- Do not enter student names, marks, work, messages or school-confidential material.
- The operator records task outcomes and your feedback only with your permission.
- Notes are paraphrased and identifying details removed before storage in the repository.
- You can ask for your feedback to be removed.
- If you are a minor, the supervising adult can stop the session at any time.

## If something goes wrong

Tell the operator. They can pause, stop and restore the application. If you see a request for
personal information or anything that looks like external transmission, stop and tell them
immediately.

Thank you for helping test whether this tool communicates its evidence and limits honestly.
