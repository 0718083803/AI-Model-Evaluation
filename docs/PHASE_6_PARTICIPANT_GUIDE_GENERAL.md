# Phase 6 Participant Guide — General User

This guide is for a supervised pilot participant. You are helping test whether Eval Lab is
understandable and safe to use. You are not being tested, and there are no wrong answers about you.

## Before you start

- The application runs only on this computer at `http://127.0.0.1:8765`.
- It is a limited pilot, not a finished commercial product.
- The dataset is prepared and synthetic. You do not need to provide personal information or your own
  files.
- External AI is switched off, so nothing is sent to an external service.
- You may stop at any time. Tell the operator if you feel uncomfortable or do not want to continue.
- If you are under 18, a parent, guardian or school representative has to approve and a supervising
  adult must be present.

## What Eval Lab does

Eval Lab compares language-model answers on a fixed set of questions. It stores the prompt, the
model output, the evaluation evidence and any human review. A score is evidence about these
responses, not proof of general model quality.

## Your tasks

1. **Find the workspace.** Use the selector at the top-left to choose **Phase 6 General Pilot**.
2. **Open the dataset.** Go to **Datasets** and open **Phase 6 General Pilot QA**. Notice that the
   version is frozen. A frozen version cannot be edited; experiments always use a frozen version.
3. **Inspect a few records.** Open the dataset from its address/link and look at the questions and
   reference answers. Note the split labels (train, dev, test).
4. **Run an experiment.** Go to **Dataset experiments → New experiment**, choose the frozen version
   and the labelled dry-run model, and start it. Watch the job progress.
5. **Read the result honestly.** Open the experiment. Find:
   - **Response rows** (one per model × question × repeat);
   - **Question rows** (distinct questions answered);
   - coverage, failures and the dry-run label.
   Explain in your own words why the response-row number can be larger.
6. **Review one answer.** Open **Human Review**, choose a response, enter a mark, then use
   **Save mark + review status**. Check that the item leaves the pending queue. A mark saved alone
   would leave it pending — the combined button applies both.
7. **Export.** Export one format (for example CSV or JSON) and open it. Check that the evidence is
   there.
8. **Name the limits.** Say at least one thing the score does **not** prove and one limitation you
   noticed (for example: matching is lexical, the model is a dry run, or there is no multi-user
   login).

## What to say out loud

The operator may ask you to explain a screen in your own words. This helps find confusing labels.
Please say when something is unclear rather than guessing.

## Known limitations you may see

- `normalized_match` ignores case, punctuation and extra spaces, but it still rejects paraphrases
  and extra words. A correct sentence with different wording can be scored incorrect.
- `contains` only checks that the reference phrase appears; it can accept a sentence that says
  something contradictory elsewhere.
- The dry-run model does not perform real inference. Its outputs are workflow evidence, not model
  performance.
- There is no multi-user login. Workspaces are an application boundary for one operator.
- External AI, OCR, real multi-model comparison, physical reboot and device testing are outside this
  pilot's verified scope.

## Your data

No personal data is required. The operator records task outcomes and your feedback with your
permission. You can ask for your feedback to be removed. Do not enter student data, confidential
school material or anyone else's personal information.

## If something goes wrong

Tell the operator immediately. They can pause, stop and restore the application. Your session can
end at any point.

Thank you for helping test the workflow and the honesty of its labels.
