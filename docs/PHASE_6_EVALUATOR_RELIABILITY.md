# Phase 6 Evaluator Reliability

Date: 2026-12-12
Scope: deterministic and model-based evaluators used by dataset experiments

## 1. Purpose

This review asks a narrower question than "does the evaluator agree with a human?" It asks whether
each evaluator does exactly what its label claims, fails honestly when evidence is missing, and
states its limits where a user could otherwise over-trust a score. No claim of semantic correctness
is made.

## 2. What each evaluator measures

| Method | Measured behaviour | What it does not do |
|---|---|---|
| `exact_match` | Character equality after trimming outer whitespace | Ignores nothing else; case, punctuation and wording matter |
| `normalized_match` | Equality after Unicode NFKC, case folding, punctuation removal and whitespace collapse | Does not detect paraphrase, entailment or contradiction; extra words fail |
| `contains` | Reference string appears in the response | Does not check that the rest of the response agrees; a contradiction can still contain the phrase |
| `reference_tokens` | Word-overlap precision/recall/F1 against the reference | Lexical similarity only; word order and meaning are not modelled |
| `numeric` | Final-number extraction with absolute/relative tolerance and optional unit | Does not solve symbolic algebra |
| `json_schema` | Parses JSON and validates a documented subset: type, required, properties, items, enum, bounds | Not a full JSON Schema implementation |
| `classification` | Normalised predicted label vs expected label | Does not judge the explanation |
| `judge` | Independent model estimate from a stored rubric | Not ground truth; can be biased or self-consistent; requires a configured independent provider |
| `human` / `none` | No automatic score; waits for a person | Does not produce a score by itself |
| `code_tests` | Explicitly skipped | No generated code is executed on the host |

## 3. Normalisation rule added in Phase 6

`normalize_answer` applies NFKC normalisation, case folding, replaces punctuation with a separator,
and collapses whitespace. Therefore:

- `Harare`, `harare`, `HARARE` and `Harare.` match;
- `New York`, `New-York` and `New   York` match;
- `The capital is Harare` does **not** match `Harare`;
- `not Harare` does **not** match `Harare`;
- `Bulawayo` does **not** match `Harare`.

`exact_match` deliberately keeps character-level strictness so a dataset author can choose between
the two behaviours.

## 4. Independently authored reliability suite

File: `backend/tests/test_evaluator_reliability.py` — 32 cases, all passing.

The cases were written from the evaluator contract rather than copied from implementation output.
They cover:

- exact match with identical text and outer whitespace;
- exact match rejecting case, punctuation and added words;
- normalised match accepting case, punctuation, whitespace and hyphen differences;
- normalised match rejecting extra words, substituted entities and negation;
- a direct comparison showing punctuation-only differences change exact but not normalised results;
- `contains` accepting a contradictory sentence that still includes the reference (documented
  limitation);
- token overlap: exact, partial (with human-review flag) and unrelated;
- numeric tolerance: equal value, formatted value, out-of-tolerance value, non-numeric text;
- classification with a label prefix and with the wrong label;
- JSON schema: valid, fenced valid, invalid type/missing required, malformed JSON;
- missing reference producing `skipped` and `None`, never zero;
- empty, timeout and runtime-failure responses producing no score;
- judge without a provider waiting for review; a non-independent judge being refused;
- `code_tests` returning explicit `skipped` with a reason.

## 5. Known reliability limits

1. **Lexical methods are not semantic.** `normalized_match`, `contains` and `reference_tokens` can
   under-credit a correct paraphrase and, for `contains`, over-credit a contradictory answer.
2. **Numeric extraction is bounded.** It extracts a final number and applies tolerance; it is not a
   symbolic mathematics engine.
3. **JSON schema is a subset.** Unsupported schema keywords are not silently enforced; the stored
   configuration should stay within the documented subset.
4. **Judge quality is unvalidated with external humans.** The judge requires an independent,
   configured provider. No external judge was enabled or tested in Phase 6, and no agreement study
   with independent human raters has been completed.
5. **Human review is a single-operator workflow.** Multiple reviewers can be recorded as separate
   evaluations, but the application has no multi-user identity or authentication. Inter-rater
   agreement is not computed.
6. **Classification metrics are descriptive.** They describe the sampled responses and do not
   establish generalisation.

## 6. Reliability conclusion

The deterministic evaluators now do what their names and explanations say under the tested cases,
and they fail with explicit non-scores when evidence is missing or execution fails. The suite does
not establish that any evaluator agrees with human judgement. That question remains part of the
external pilot and requires real participants and independently marked answers.
