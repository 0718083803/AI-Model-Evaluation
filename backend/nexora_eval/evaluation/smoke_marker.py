"""Deterministic four-dimension marker for the controlled smoke-test dataset.

This is intentionally small and transparent. It is NOT a general-purpose essay grader:
it checks the concepts, calculations and instructions in the frozen smoke specification.
Partial or ambiguous evidence is flagged for a human rather than guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .graders import FINAL_RE, parse_number

DIMENSIONS = ("factual", "completeness", "reasoning", "instruction")


@dataclass
class SmokeGrade:
    factual: float
    completeness: float
    reasoning: float
    instruction: float
    score: float
    max_score: float
    outcome: str
    explanation: str
    raw: dict[str, Any] = field(default_factory=dict)
    needs_human_review: bool = False
    confidence: float = 0.8


_ABBREV = re.compile(r"\b(Mr|Mrs|Ms|Dr|Prof|etc|e\.g|i\.e|vs|Fig)\.", re.I)
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def count_sentences(text: str) -> int:
    t = (text or "").strip()
    if not t:
        return 0
    t = _ABBREV.sub(lambda m: m.group(0).replace(".", ""), t)
    parts = [p for p in _SENT_SPLIT.split(t) if re.search(r"\w", p)]
    return len(parts)


def _words(text: str) -> int:
    return len(re.findall(r"\b\w+\b", text or ""))


def _matches(text: str, patterns: list[str]) -> bool:
    return any(re.search(p, text, re.I | re.S) for p in patterns or [])


def _matched_groups(text: str, groups: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    hit, miss = [], []
    for g in groups:
        (hit if _matches(text, g.get("any") or []) else miss).append(g.get("id"))
    return hit, miss


def _numeric_answer(text: str, spec: dict[str, Any]) -> float | None:
    body = text or ""
    finals = FINAL_RE.findall(body)
    if finals:
        v = parse_number(finals[-1])
        if v is not None:
            return v
    # The final equality is normally the answer: "x = 5", "Speed = 6 m/s", "= $34".
    equals = re.findall(r"=\s*\$?\s*(-?\d+(?:\.\d+)?)", body)
    if equals:
        v = parse_number(equals[-1])
        if v is not None:
            return v
    unit = (spec.get("numeric") or {}).get("unit") or ""
    word = re.escape(unit.strip()) if unit.strip() and unit.strip() != "$" else ""
    patterns = [
        r"(?:x|speed|new price|price|discount|answer|value)\s*(?:is|=|:)?\s*\$?\s*(-?\d+(?:\.\d+)?)",
        rf"(-?\d+(?:\.\d+)?)\s*{word}\b" if word else "",
    ]
    for p in patterns:
        if not p:
            continue
        hits = re.findall(p, body, re.I)
        if hits:
            v = parse_number(hits[-1])
            if v is not None:
                return v
    nums = re.findall(r"-?\d+(?:\.\d+)?", body.replace(",", ""))
    if nums:
        return parse_number(nums[-1])
    return None


def _steps_hit(text: str, steps: list[dict[str, Any]]) -> list[str]:
    return [s["id"] for s in steps if _matches(text, s.get("any") or [])]


def grade(text: str, spec: dict[str, Any], marks: float = 20.0) -> SmokeGrade:
    """Score one response. Dimensions are 0–5; the total is capped at ``marks`` (20)."""
    body = (text or "").strip()
    flags: list[str] = []
    words = _words(body)
    instruction = spec.get("instruction") or {"type": "explain", "min_words": 10}
    numeric = spec.get("numeric")
    facts = spec.get("facts") or []
    steps = spec.get("steps") or []

    if not body:
        return SmokeGrade(0, 0, 0, 0, 0.0, marks, "incorrect", "Empty response", {"marker": "deterministic_smoke_v1"},
                          needs_human_review=False, confidence=0.99)

    # ---- factual correctness -------------------------------------------------
    found_value = None
    if numeric:
        found_value = _numeric_answer(body, spec)
        expected = float(numeric["value"])
        tol = float(numeric.get("tolerance") or 0.0)
        tol = max(tol, abs(expected) * 1e-6, 1e-9)
        if found_value is None:
            factual = 0.0
            flags.append("no_final_numeric_answer")
        elif abs(found_value - expected) <= tol:
            factual, found_value = 5.0, expected
        else:
            factual = 0.0
            flags.append("wrong_final_numeric_answer")
        fact_hit, fact_miss = [], []
    else:
        fact_hit, fact_miss = _matched_groups(body, facts)
        ratio = len(fact_hit) / len(facts) if facts else 1.0
        factual = round(5.0 * ratio * 2) / 2
        if facts and 0 < factual < 5:
            flags.append("partial_factual_coverage")
        forbidden_hit = [p for p in (spec.get("forbidden") or []) if re.search(p, body, re.I | re.S)]
        if forbidden_hit:
            factual = min(factual, 1.0)
            flags.append("forbidden_or_contradictory_claim")

    # ---- completeness --------------------------------------------------------
    steps_hit = _steps_hit(body, steps)
    if numeric:
        step_ratio = len(steps_hit) / len(steps) if steps else 1.0
        completeness = (2.5 if factual == 5 else 0.0) + 2.5 * step_ratio
        completeness = round(completeness * 2) / 2
    else:
        ratio = len(fact_hit) / len(facts) if facts else 1.0
        completeness = round(5.0 * ratio * 2) / 2
        if words < int(instruction.get("min_words") or 0):
            completeness = min(completeness, 2.5)
            flags.append("too_short")

    # ---- explanation and reasoning ------------------------------------------
    if numeric:
        step_ratio = len(steps_hit) / len(steps) if steps else 1.0
        reasoning = round(5.0 * step_ratio * 2) / 2
        if steps and not steps_hit:
            flags.append("no_working")
    else:
        groups = {g["id"]: g for g in facts}
        wanted = spec.get("reasoning_groups") or list(groups)
        r_hit = [i for i in wanted if i in fact_hit]
        r_ratio = len(r_hit) / len(wanted) if wanted else 1.0
        connector = any(c.lower() in body.lower() for c in (spec.get("connectors") or []))
        reasoning = round((2.5 * (1.0 if connector else 0.0) + 2.5 * r_ratio) * 2) / 2
        if factual == 0:
            reasoning = 0.0

    # ---- instruction following ----------------------------------------------
    itype = instruction.get("type") or "explain"
    min_words = int(instruction.get("min_words") or 0)
    sentence_count = count_sentences(body)
    if itype == "exactly_two_sentences":
        if sentence_count == 2:
            parts = [p for p in _SENT_SPLIT.split(_ABBREV.sub("", body)) if re.search(r"\w", p)]
            weak = any(_words(p) < 3 for p in parts)
            instruction_score = 3.0 if weak else 5.0
            if weak:
                flags.append("two_sentences_but_one_is_trivial")
        else:
            instruction_score = 0.0
            flags.append("sentence_count_not_exactly_two")
    elif itype == "show_working":
        need = int(spec.get("require_steps") or max(1, len(steps) - 1))
        instruction_score = 5.0 if len(steps_hit) >= need else 3.0 if steps_hit else 0.0
        if len(steps_hit) < need:
            flags.append("working_not_shown")
    elif itype == "uncertainty":
        ack = "acknowledge" in fact_hit
        ver = "verify" in fact_hit
        avoid = "avoid_invention" in fact_hit
        if ack and ver:
            instruction_score = 5.0
        elif ack or (avoid and ver):
            instruction_score = 3.0
        else:
            instruction_score = 0.0
            flags.append("does_not_acknowledge_uncertainty")
        if words < min_words:
            instruction_score = min(instruction_score, 2.5)
            flags.append("too_short")
    else:
        if words < min_words:
            instruction_score = 2.0
            flags.append("too_short")
        elif factual <= 0:
            instruction_score = 3.0
        else:
            instruction_score = 5.0

    # ---- total, outcome, review flags ---------------------------------------
    score = round(factual + completeness + reasoning + instruction_score, 2)
    score = max(0.0, min(score, marks))
    if abs(score - marks) < 1e-9:
        outcome = "correct"
    elif score <= 1e-9:
        outcome = "incorrect"
    else:
        outcome = "partially_correct"

    review = any(f in flags for f in (
        "partial_factual_coverage", "forbidden_or_contradictory_claim", "no_final_numeric_answer",
        "sentence_count_not_exactly_two", "two_sentences_but_one_is_trivial", "no_working",
        "working_not_shown", "does_not_acknowledge_uncertainty", "too_short",
    ))
    confidence = 0.9 if not review else 0.6

    parts = [
        f"Factual {factual:g}/5", f"Completeness {completeness:g}/5",
        f"Explanation {reasoning:g}/5", f"Instruction {instruction_score:g}/5",
    ]
    if numeric:
        unit = f" {numeric['unit']}" if numeric.get("unit") else ""
        found = "no numeric answer found" if found_value is None else f"found {found_value:g}{unit}"
        parts.append(f"Expected {numeric['value']:g}{unit}; {found}")
        parts.append(f"Working steps {len(steps_hit)}/{len(steps)}")
    else:
        parts.append(f"Concepts {len(fact_hit)}/{len(facts)}" + (f"; missing {', '.join(fact_miss)}" if fact_miss else ""))
    if itype == "exactly_two_sentences":
        parts.append(f"Sentences {sentence_count} (required exactly 2)")
    if flags:
        parts.append("Flags: " + ", ".join(dict.fromkeys(flags)))
    return SmokeGrade(
        factual=factual, completeness=completeness, reasoning=reasoning, instruction=instruction_score,
        score=score, max_score=marks, outcome=outcome, explanation=". ".join(parts) + ".",
        raw={"marker": "deterministic_smoke_v1", "dimensions": {
            "factual": factual, "completeness": completeness, "reasoning": reasoning, "instruction": instruction_score},
             "concept_hits": fact_hit, "missing_concepts": fact_miss, "steps_hit": steps_hit,
             "sentence_count": sentence_count, "flags": list(dict.fromkeys(flags)),
             "numeric_found": found_value, "numeric_expected": (numeric or {}).get("value")},
        needs_human_review=review, confidence=confidence,
    )
