"""Deterministic graders: multiple choice (exact) and numeric (tolerance)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction


@dataclass
class GradeResult:
    outcome: str  # correct | incorrect | unanswered
    score: float
    max_score: float
    method: str
    explanation: str
    parsed: dict = field(default_factory=dict)


FINAL_RE = re.compile(r"final\s+answer\s*[:\-]\s*(.+)$", re.I | re.M)


def extract_choice(text: str, valid: set[str]) -> tuple[str | None, str]:
    """Return (letter, how). Ambiguous answers return None."""
    if not text or not text.strip():
        return None, "empty"
    finals = FINAL_RE.findall(text)
    if finals:
        m = re.match(r"\(?\s*([A-Ha-h])\s*\)?(?:[\s.:)]|$)", finals[-1].strip())
        if m and m.group(1).upper() in valid:
            return m.group(1).upper(), "final_answer_line"
    for pat in (r"\banswer\s*(?:is|:)\s*\(?([A-H])\)?\b", r"\bcorrect\s+(?:answer|option)\s+is\s+\(?([A-H])\)?\b",
                r"\boption\s+\(?([A-H])\)?\s+is\s+correct"):
        hits = {h.upper() for h in re.findall(pat, text, re.I)} & valid
        if len(hits) == 1:
            return hits.pop(), "answer_phrase"
        if len(hits) > 1:
            return None, "ambiguous"
    stripped = text.strip()
    m = re.fullmatch(r"\(?([A-Ha-h])\)?[.)]?", stripped)
    if m and m.group(1).upper() in valid:
        return m.group(1).upper(), "bare_letter"
    m = re.match(r"^\(?([A-H])\)[\s.]", stripped)
    if m and m.group(1) in valid:
        return m.group(1), "leading_letter"
    return None, "not_found"


def grade_mcq(text: str, correct: str, options: dict[str, str] | None, marks: float) -> GradeResult:
    valid = set((options or {}).keys()) or set("ABCD")
    letter, how = extract_choice(text, valid)
    if letter is None:
        return GradeResult("unanswered", 0.0, marks, "mcq_exact",
                           "No single option could be identified" + (" (ambiguous)" if how == "ambiguous" else ""), {"how": how})
    ok = letter == correct.upper()
    return GradeResult("correct" if ok else "incorrect", marks if ok else 0.0, marks, "mcq_exact",
                       f"Selected {letter}; key {correct.upper()}", {"selected": letter, "how": how})


NUM_RE = re.compile(r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s*[x×]\s*10\^?\s*[-+]?\d+|[eE][-+]?\d+)?|[-+]?\d+\s*/\s*\d+")


def parse_number(s: str) -> float | None:
    s = s.strip().replace("−", "-")
    m = NUM_RE.search(s)
    if not m:
        return None
    tok = m.group(0).replace(",", "").replace(" ", "")
    try:
        if "/" in tok:
            return float(Fraction(tok))
        mm = re.match(r"([-+]?[\d.]+)[x×]10\^?([-+]?\d+)", tok)
        if mm:
            return float(mm.group(1)) * 10 ** int(mm.group(2))
        return float(tok)
    except (ValueError, ZeroDivisionError):
        return None


def extract_final_number(text: str) -> tuple[float | None, str]:
    finals = FINAL_RE.findall(text or "")
    if finals:
        v = parse_number(finals[-1])
        if v is not None:
            return v, "final_answer_line"
    nums = NUM_RE.findall(text or "")
    if nums:
        v = parse_number(nums[-1])
        return v, "last_number_in_text"
    return None, "not_found"


def grade_numeric(text: str, expected: float, marks: float, abs_tol: float | None = None, rel_tol: float | None = None,
                  unit: str | None = None) -> GradeResult:
    val, how = extract_final_number(text)
    if val is None:
        return GradeResult("unanswered", 0.0, marks, "numeric", "No numeric final answer found", {"how": how})
    tol = max(abs_tol or 0.0, abs(expected) * (rel_tol if rel_tol is not None else 0.01), 1e-9)
    ok = abs(val - expected) <= tol
    note = f"Parsed {val:g} ({how}); expected {expected:g} ± {tol:g}"
    unit_ok = None
    if unit:
        finals = FINAL_RE.findall(text or "")
        tail = finals[-1] if finals else text[-80:]
        unit_ok = unit.lower().replace(" ", "") in tail.lower().replace(" ", "")
        if not unit_ok:
            note += f"; expected unit '{unit}' not found (not penalised)"
    return GradeResult("correct" if ok else "incorrect", marks if ok else 0.0, marks, "numeric", note,
                       {"value": val, "how": how, "tolerance": tol, "unit_ok": unit_ok, "less_reliable": how != "final_answer_line"})
