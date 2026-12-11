"""Deterministic question validation. No AI is involved, and nothing here approves anything."""
from __future__ import annotations

import hashlib
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..orm import MarkingRubric, Question, ReferenceAnswer

CMD_WORDS = re.compile(
    r"\b(what|why|how|which|who|when|where|explain|describe|define|state|list|name|identify|calculate|find|"
    r"give|outline|suggest|discuss|compare|show|determine|evaluate|solve|work out|draw|trace|demonstrate|mention|choose|write|examine|analyse|analyze|assess|justify)\b",
    re.I,
)


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text.lower())).strip()


def shingles(text: str, n: int = 5) -> set[str]:
    w = normalise(text).split()
    return {" ".join(w[i : i + n]) for i in range(max(0, len(w) - n + 1))}


def content_hash(text: str) -> str:
    """Stable hash of normalised question wording (duplicate prevention)."""
    return hashlib.sha1(normalise(text or "").encode()).hexdigest()


DIFFICULTIES = {"easy", "medium", "hard"}
STOPWORDS = set("""the a an and or of to in on for with by from at as is are was were be been being this that these those it its
which who whom whose what when where why how not no yes can could should would will shall may might must do does did
has have had their there they them then than so such into onto over under about also each any all some more most other""".split())

UNIT_WORDS = {"m", "cm", "mm", "km", "kg", "g", "mg", "s", "min", "h", "n", "j", "kj", "w", "kw", "v", "a", "ohm", "ohms", "pa", "kpa",
              "l", "ml", "mol", "k", "c", "°c", "%", "m/s", "m/s2", "m/s²", "km/h", "g/cm3", "kg/m3", "cm2", "cm3", "m2", "m3",
              "cm²", "cm³", "m²", "m³", "hz", "kwh", "dollars", "usd", "$"}
_ARITH = re.compile(r"(-?\d+(?:\.\d+)?)\s*([+\-×x*/÷])\s*(-?\d+(?:\.\d+)?)\s*=\s*(-?\d+(?:\.\d+)?)")


def arithmetic_issues(text: str) -> list[str]:
    """Checks simple 'a op b = c' statements in working/answers (deterministic)."""
    out = []
    for a, op, b, c in _ARITH.findall((text or "").replace(",", "")):
        x, y, z = float(a), float(b), float(c)
        if op == "+":
            v = x + y
        elif op == "-":
            v = x - y
        elif op in "×x*":
            v = x * y
        else:
            if y == 0:
                out.append(f"{a} {op} {b}: division by zero")
                continue
            v = x / y
        if abs(v - z) > max(0.011, abs(v) * 0.01):
            out.append(f"{a} {op} {b} = {c} (should be {v:g})")
    return out


def grounding_ratio(answer: str, source: str) -> float | None:
    """Share of the answer's content words that also occur in the source passage. Low values suggest
    claims the passage does not support (a heuristic, not proof either way)."""
    words = [w for w in normalise(answer).split() if len(w) > 4 and w not in STOPWORDS and not w.isdigit()]
    if len(words) < 4:
        return None
    src = set(normalise(source).split())
    stems = {w[:6] for w in src}
    return sum(1 for w in words if w in src or w[:6] in stems) / len(words)


#: Values small models copy from a prompt's JSON template instead of writing content.
PLACEHOLDER_RE = re.compile(
    r"^\s*(?:\.{2,}|…|the full model answer|creditable point|point that earns a mark|what earns the mark|"
    r"a specific (?:fact|point).*|step-by-step working.*|your (?:new question|short final answer|answer)|"
    r"easy\|medium\|hard|agree\|disagree\|uncertain|n/?a|null|todo|description)\s*[.:]?\s*$", re.I)


def is_placeholder(v: Any) -> bool:
    return isinstance(v, str) and bool(PLACEHOLDER_RE.match(v)) or (isinstance(v, str) and v.strip().endswith(": ..."))


def placeholder_issues(item: dict[str, Any]) -> list[dict[str, str]]:
    """Template echoes in answer/rubric/question text (common with 0.5B-1B models)."""
    out: list[dict[str, str]] = []
    if not isinstance(item, dict):
        return out
    for k in ("question_text", "reference_answer", "final_answer"):
        v = item.get(k)
        if is_placeholder(v) or (isinstance(v, str) and re.search(r"(?m)^\s*the full model answer\s*$", v, re.I)):
            out.append({"code": "placeholder_text", "severity": "error", "message": f"{k} repeats the prompt template ({str(v)[:60]!r})"})
    rub = item.get("rubric")
    if isinstance(rub, list) and rub and all(isinstance(r, dict) for r in rub):
        bad = [r.get("description") for r in rub if is_placeholder(r.get("description"))]
        if bad:
            out.append({"code": "placeholder_text", "severity": "error",
                        "message": f"rubric repeats the prompt template ({len(bad)} of {len(rub)} points, e.g. {str(bad[0])[:40]!r})"})
    return out


def structural_issues(item: dict[str, Any], *, question_types: list[str], require_options_for_mcq: bool = True) -> list[dict[str, str]]:
    """Stage A: structural validation of one raw model output item (before anything is stored)."""
    issues: list[dict[str, str]] = []

    def add(code: str, msg: str, severity: str = "error") -> None:
        issues.append({"code": code, "severity": severity, "message": msg})

    if not isinstance(item, dict):
        return [{"code": "malformed", "severity": "error", "message": "Item is not a JSON object"}]
    qt = item.get("question_text")
    if not isinstance(qt, str) or len(qt.strip()) < 10:
        add("missing_field", "question_text missing or too short")
    marks = item.get("marks")
    if isinstance(marks, bool) or not isinstance(marks, (int, float)) or not (0 < float(marks) <= 50):
        add("invalid_marks", f"marks must be a number in (0, 50], got {marks!r}")
    qtype = str(item.get("question_type") or "").strip().lower().replace(" ", "_").replace("-", "_")
    if qtype and qtype not in question_types and qtype not in ("mcq", "short", "calculations"):
        add("invalid_question_type", f"unknown question_type {qtype!r}", "warning")
    diff = str(item.get("difficulty") or "").lower()
    if diff and diff not in DIFFICULTIES:
        add("invalid_difficulty", f"difficulty must be easy/medium/hard, got {diff!r}", "warning")
    ans = item.get("reference_answer")
    if not isinstance(ans, str) or not ans.strip():
        if not item.get("correct_option") and item.get("numeric_answer") is None:
            add("missing_field", "reference_answer missing")
    rub = item.get("rubric")
    if rub is not None and not isinstance(rub, list):
        add("invalid_rubric", "rubric must be a list")
    elif isinstance(rub, list):
        for r in rub:
            if not isinstance(r, dict) or not str(r.get("description", "")).strip():
                add("invalid_rubric", "rubric item without description")
                break
            m = r.get("marks")
            if isinstance(m, bool) or not isinstance(m, (int, float)) or m < 0:
                add("invalid_rubric", f"rubric item marks invalid: {m!r}")
                break
    issues += placeholder_issues(item)
    if qtype in ("multiple_choice", "mcq") and require_options_for_mcq:
        opts = item.get("options")
        if not isinstance(opts, dict) or len(opts) < 3:
            add("mcq_options", "multiple-choice item needs at least 3 options")
        elif item.get("correct_option") not in opts:
            add("mcq_answer", "correct_option is not one of the options")
    for k in ("acceptable_alternatives", "common_misconceptions"):
        v = item.get(k)
        if v is not None and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
            add("invalid_type", f"{k} must be a list of strings", "warning")
    return issues


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def verbatim_overlap(question: str, source: str, n: int = 8) -> float:
    """Fraction of the question's n-word sequences that appear verbatim in the source."""
    q = shingles(question, n)
    if not q:
        return 0.0
    return len(q & shingles(source, n)) / len(q)


def latest_answer(session: Session, qid: str) -> ReferenceAnswer | None:
    return session.scalar(select(ReferenceAnswer).where(ReferenceAnswer.question_id == qid).order_by(ReferenceAnswer.version.desc()))


def latest_rubric(session: Session, qid: str) -> MarkingRubric | None:
    return session.scalar(select(MarkingRubric).where(MarkingRubric.question_id == qid).order_by(MarkingRubric.version.desc()))


def validate_question(session: Session, q: Question, corpus: list[Question] | None = None) -> dict[str, Any]:
    issues: list[dict[str, str]] = []

    def add(code: str, severity: str, msg: str) -> None:
        issues.append({"code": code, "severity": severity, "message": msg})

    ans = latest_answer(session, q.id)
    rub = latest_rubric(session, q.id)
    text = (q.question_text or "").strip()

    if len(text) < 12:
        add("unclear_wording", "error", "Question text is very short")
    elif not CMD_WORDS.search(text) and "?" not in text and q.question_type != "multiple_choice":
        add("unclear_wording", "warning", "No question word, command word or question mark found")
    if not q.subject:
        add("missing_subject", "error", "Subject metadata is missing")
    if q.marks is None or q.marks <= 0:
        add("incorrect_marks", "error", "Marks are missing or not positive")
    if q.question_type == "multiple_choice":
        if not q.options or len(q.options) < 3:
            add("mcq_options", "error", "Multiple-choice question has fewer than 3 options")
        if not ans or not ans.correct_option:
            add("missing_answer", "error", "Multiple-choice question has no correct option")
        elif q.options and ans.correct_option not in q.options:
            add("contradictory_answer", "error", f"Correct option {ans.correct_option} is not one of the options")
    if not ans or not (ans.answer_text or "").strip() and not ans.correct_option and ans.numeric_answer is None:
        add("missing_answer", "error", "No reference answer")
    if q.question_type in ("calculation",) and ans and ans.numeric_answer is None:
        add("numeric_answer", "warning", "Calculation question has no numeric answer for deterministic marking")
    if q.question_type != "multiple_choice":
        if not rub or not rub.criteria:
            add("empty_rubric", "error", "Marking rubric is empty")
        else:
            total = sum(float(c.get("marks", 0)) for c in rub.criteria)
            if q.marks is not None:
                if rub.mode == "pool":
                    if abs(rub.total_marks - q.marks) > 1e-6:
                        add("incorrect_marks", "error", f"Rubric cap {rub.total_marks:g} differs from question marks {q.marks:g}")
                    if total + 1e-6 < q.marks:
                        add("incorrect_marks", "error", f"Creditable points total {total:g}, less than {q.marks:g} marks")
                elif abs(total - q.marks) > 1e-6:
                    add("incorrect_marks", "error", f"Rubric criteria sum to {total:g} but the question is worth {q.marks:g}")
            if any(not str(c.get("description", "")).strip() for c in rub.criteria):
                add("empty_rubric", "error", "A rubric criterion has no description")
    if ans and ans.numeric_answer is not None and ans.answer_text:
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", ans.answer_text.replace(",", ""))]
        if nums and not any(abs(n - ans.numeric_answer) <= max(1e-9, abs(ans.numeric_answer) * 0.01) for n in nums):
            add("contradictory_answer", "warning", "Numeric answer does not appear in the written answer")
    if q.has_diagram:
        add("unsupported_diagram", "warning", "Question references a figure/table that the tested model cannot see")
    flags = set(q.flags or [])
    if "NEEDS_SOURCE_VISUAL_REVIEW" in flags:
        add("visual_review_required", "error", "An essential diagram/table is not available: a reviewer must check the "
            "original paper and mark the visual as reviewed before approval")
    if "ANSWER_UNCERTAIN" in flags:
        add("answer_uncertain", "warning", "The model was not confident in this answer; check it carefully")
    if q.origin != "manual" and not q.record_label:
        add("missing_label", "error", "Record label (SYNTHETIC_BENCHMARK_QUESTION / SOURCE_EXAM_QUESTION) missing")
    if q.difficulty and q.difficulty not in DIFFICULTIES:
        add("invalid_difficulty", "error", f"Difficulty must be easy, medium or hard (got {q.difficulty})")
    if q.question_type == "multiple_choice" and q.options and len({normalise(v) for v in q.options.values()}) < len(q.options):
        add("mcq_options", "error", "Two multiple-choice options are identical")
    if q.origin == "exam_extracted" and q.marks_source not in ("printed", "manual"):
        add("marks_not_printed", "warning", "Marks were not printed on the paper; a reviewer must confirm them (never invented)")
    if ans:
        both = " ".join(x for x in (ans.working, ans.answer_text) if x)
        for msg in arithmetic_issues(both):
            add("arithmetic_inconsistent", "warning", f"Arithmetic check failed: {msg}")
        if ans.unit and ans.numeric_answer is not None and ans.answer_text and ans.unit.lower() not in ans.answer_text.lower():
            add("unit_inconsistent", "warning", f"Unit '{ans.unit}' does not appear in the written answer")
        qunits = {u for u in re.findall(r"\bin\s+([a-zA-Z°/²³0-9%$]+)", text)} & UNIT_WORDS
        if qunits and ans.unit and ans.unit.lower() not in {u.lower() for u in qunits}:
            add("unit_inconsistent", "warning", f"Question asks for {', '.join(sorted(qunits))} but the answer unit is {ans.unit}")
        if q.question_type not in ("multiple_choice", "calculation") and q.marks and ans.answer_text:
            if len(ans.answer_text.split()) < 3 * min(q.marks, 6) and q.marks >= 2:
                add("answer_brief", "warning", f"Reference answer seems short for {q.marks:g} marks")
        subparts = re.findall(r"\(([b-h])\)", text)
        if subparts and ans.answer_text and not all(f"({s})" in (ans.answer_text + (ans.working or "")) for s in subparts):
            add("subparts_unanswered", "warning", "The question has sub-parts that the answer does not address separately")
        if q.origin == "textbook_generated" and q.source_passage and ans.answer_text:
            g = grounding_ratio(ans.answer_text, q.source_passage)
            if g is not None and g < 0.35:
                add("unsupported_claims", "warning", f"Only {g:.0%} of the answer's key words appear in the source passage; "
                    "check for claims the passage does not support")
    if not q.source_document_id and q.origin != "manual":
        add("missing_source", "error", "No source document reference")
    if q.origin != "manual" and not q.source_pages:
        add("missing_source", "warning", "No source page reference")
    if q.origin == "textbook_generated" and q.source_passage:
        ov = verbatim_overlap(text, q.source_passage)
        if ov >= 0.3:
            add("textbook_wording", "warning", f"{ov:.0%} of the question's 8-word sequences appear verbatim in the source")
    if not q.objective_verified and q.learning_objective:
        add("objective_unverified", "info", "Learning objective is not verified against a syllabus")

    if corpus is not None:
        sh = shingles(text, 3)
        for other in corpus:
            if other.id == q.id or other.status in ("REJECTED", "RETIRED"):
                continue
            if normalise(other.question_text) == normalise(text):
                add("duplicate", "error", f"Exact duplicate of {other.id}")
                break
            sim = jaccard(sh, shingles(other.question_text, 3))
            if sim >= 0.7:
                add("near_duplicate", "warning", f"Near-duplicate ({sim:.0%}) of {other.id}")
                break
    errors = sum(1 for i in issues if i["severity"] == "error")
    return {"issues": issues, "errors": errors, "ok": errors == 0}


def validate_all(session: Session, ids: list[str] | None = None) -> int:
    corpus = list(session.scalars(select(Question)))
    targets = [q for q in corpus if ids is None or q.id in ids]
    for q in targets:
        q.validation = validate_question(session, q, corpus)
    return len(targets)
