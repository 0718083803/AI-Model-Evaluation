"""Independently authored evaluator reliability cases.

Each case states what the deterministic evaluator should and should not credit. The cases
deliberately include punctuation, capitalisation, paraphrases, negations and missing evidence
so the limits of lexical scoring stay visible instead of being treated as semantic judgement.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from eval_lab.platform import evaluators


def rec(prompt, reference=None, metadata=None):
    return SimpleNamespace(input={"prompt": prompt}, reference=reference or {}, metadata_json=metadata or {})


def schema(method, max_score=1, **evaluation):
    return {"task_type": "qa", "evaluation": {"method": method, "max_score": max_score, **evaluation}}


# ---------------------------------------------------------------- exact matching
@pytest.mark.parametrize("response", ["Harare", "  Harare  "])
def test_exact_match_accepts_identical_text_and_outer_whitespace(response):
    v = evaluators.evaluate(rec("Capital of Zimbabwe?", {"answer": "Harare"}), schema("exact_match"), response)
    assert v.outcome == "correct" and v.score == 1 and v.method == "exact_match"


@pytest.mark.parametrize("response", ["harare", "Harare.", "Harare, Zimbabwe"])
def test_exact_match_rejects_case_punctuation_and_additions(response):
    v = evaluators.evaluate(rec("Capital of Zimbabwe?", {"answer": "Harare"}), schema("exact_match"), response)
    assert v.outcome == "incorrect" and v.score == 0


# ------------------------------------------------------------ normalised matching
@pytest.mark.parametrize("response", [
    "harare",
    "HARARE",
    "Harare.",
    " Harare! ",
    "New   York",
    "New-York",
])
def test_normalised_match_ignores_case_punctuation_and_whitespace(response):
    reference = "New York" if "New" in response else "Harare"
    v = evaluators.evaluate(rec("Q", {"answer": reference}), schema("normalized_match"), response)
    assert v.outcome == "correct", (response, v.explanation)


@pytest.mark.parametrize("response, reference", [
    ("The capital is Harare.", "Harare"),          # extra words
    ("Harare is the capital", "Harare"),
    ("Harare, not Bulawayo", "Harare"),            # extra content
    ("Bulawayo", "Harare"),                        # substituted entity
    ("not Harare", "Harare"),                      # negation
])
def test_normalised_match_still_rejects_paraphrase_or_extra_words(response, reference):
    v = evaluators.evaluate(rec("Q", {"answer": reference}), schema("normalized_match"), response)
    assert v.outcome == "incorrect"
    assert "case, punctuation and whitespace ignored" in v.explanation


def test_normalised_match_reports_exact_versus_punctuation_only():
    strict = evaluators.evaluate(rec("Q", {"answer": "Harare"}), schema("exact_match"), "Harare.")
    loose = evaluators.evaluate(rec("Q", {"answer": "Harare"}), schema("normalized_match"), "Harare.")
    assert strict.outcome == "incorrect"
    assert loose.outcome == "correct"


# ---------------------------------------------------------------- contains
def test_contains_is_lexical_and_can_accept_a_contradiction():
    reference = "Harare"
    direct = evaluators.evaluate(rec("Q", {"answer": reference}), schema("contains"), "Harare is the capital.")
    assert direct.outcome == "correct"
    contradictory = evaluators.evaluate(rec("Q", {"answer": reference}), schema("contains"),
                                        "Harare is not the capital.")
    assert contradictory.outcome == "correct"
    missing = evaluators.evaluate(rec("Q", {"answer": reference}), schema("contains"), "Bulawayo is the capital.")
    assert missing.outcome == "incorrect"


# ---------------------------------------------------------------- token overlap
def test_reference_tokens_scores_exact_partial_and_unrelated_answers():
    reference = "water moves by osmosis through a membrane"
    exact = evaluators.evaluate(rec("Q", {"summary": reference}), schema("reference_tokens", min_f1=0.6), reference)
    assert exact.outcome == "correct" and exact.score == 1
    partial = evaluators.evaluate(rec("Q", {"summary": reference}), schema("reference_tokens", min_f1=0.6),
                                  "water moves through a membrane today")
    assert partial.outcome == "partially_correct"
    assert partial.needs_human_review is True
    unrelated = evaluators.evaluate(rec("Q", {"summary": reference}), schema("reference_tokens", min_f1=0.6),
                                    "photosynthesis uses sunlight")
    assert unrelated.outcome == "incorrect" and unrelated.score == 0


# ---------------------------------------------------------------- numeric
def test_numeric_uses_configured_tolerance_not_exact_text():
    s = schema("numeric", max_score=2, expected=5, tolerance=0.01)
    assert evaluators.evaluate(rec("Q"), s, "5").score == 2
    assert evaluators.evaluate(rec("Q"), s, "the answer is 5.00").outcome == "correct"
    assert evaluators.evaluate(rec("Q"), s, "5.1").outcome == "incorrect"
    assert evaluators.evaluate(rec("Q"), s, "five").outcome != "correct"


# ---------------------------------------------------------------- classification
def test_classification_handles_label_prefixes_and_rejects_other_labels():
    s = {"task_type": "classification", "labels": ["A", "B"],
         "evaluation": {"method": "classification", "max_score": 1}}
    assert evaluators.evaluate(rec("Q", {"label": "B"}), s, "Label: B").outcome == "correct"
    assert evaluators.evaluate(rec("Q", {"label": "B"}), s, "A").outcome == "incorrect"


# ---------------------------------------------------------------- JSON schema
def test_json_schema_check_accepts_fenced_json_and_rejects_invalid_output():
    s = {"task_type": "structured_output", "evaluation": {
        "method": "json_schema", "max_score": 1,
        "schema": {"type": "object", "required": ["name"],
                   "properties": {"name": {"type": "string"}, "n": {"type": "integer"}}}}}
    assert evaluators.evaluate(rec("Q"), s, '{"name":"x","n":2}').outcome == "correct"
    assert evaluators.evaluate(rec("Q"), s, '```json\n{"name":"x","n":2}\n```').outcome == "correct"
    invalid = evaluators.evaluate(rec("Q"), s, '{"n":"two"}')
    assert invalid.outcome == "incorrect" and "missing required" in invalid.explanation
    broken = evaluators.evaluate(rec("Q"), s, "{not json")
    assert broken.outcome == "incorrect" and broken.score == 0


# ---------------------------------------------------------------- missing evidence
@pytest.mark.parametrize("method", ["exact_match", "normalized_match", "contains", "reference_tokens", "numeric",
                                    "classification"])
def test_missing_reference_is_skipped_not_scored_zero(method):
    v = evaluators.evaluate(rec("Q"), schema(method), "some answer")
    assert v.outcome == "skipped" and v.score is None


def test_empty_and_failed_generations_are_not_scored():
    empty = evaluators.evaluate(rec("Q", {"answer": "4"}), schema("normalized_match"), "")
    timeout = evaluators.evaluate(rec("Q", {"answer": "4"}), schema("normalized_match"), "", status="timeout")
    failure = evaluators.evaluate(rec("Q", {"answer": "4"}), schema("normalized_match"), "", status="runtime_failure")
    assert empty.outcome == "unanswered" and empty.score is None
    assert timeout.outcome == "timeout" and timeout.score is None
    assert failure.outcome == "runtime_failure" and failure.score is None


# ---------------------------------------------------------------- judge and unsupported
def test_judge_without_provider_waits_for_human_review():
    v = evaluators.evaluate(rec("Q", {"answer": "x"}), schema("judge"), "x", judge_provider=None)
    assert v.outcome == "pending_review" and v.score is None and v.needs_human_review


def test_non_independent_judge_is_refused():
    v = evaluators.evaluate(rec("Q", {"answer": "x"}), schema("judge"), "x", judge_provider=object(),
                            judge_independent=False)
    assert v.outcome == "evaluation_failure" and v.score is None


def test_code_tests_are_explicitly_unsupported_not_zero():
    v = evaluators.evaluate(rec("Q"), {"task_type": "code_generation",
                                       "evaluation": {"method": "code_tests", "max_score": 1}}, "print(1)")
    assert v.outcome == "skipped" and v.score is None
    assert "not executed" in v.explanation
