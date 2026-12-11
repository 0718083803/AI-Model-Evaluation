"""Dataset Studio services: exam import, AI-assisted drafting, human review."""
from __future__ import annotations

import logging
import re
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import GenerationDefaults
from ..db import session_scope
from ..documents.service import check_benchmark_use, check_local_operation, current_classification
from ..jobs import JobContext, handler
from ..orm import (
    QUESTION_TYPES, RECORD_LABELS, Document, ExtractedPage, MarkingRubric, Question, ReferenceAnswer, ReviewDecision, audit,
)
from ..providers.registry import ensure_external_allowed, extract_json, provider_for_role
from . import prompts
from .exam_extract import FIGURE_RE, extract_questions
from .validation import content_hash, latest_answer, latest_rubric, validate_all, validate_question

log = logging.getLogger(__name__)


# ----------------------------------------------------------------- LLM output schemas
class RubricItem(BaseModel):
    description: str = Field(min_length=1)
    marks: float = Field(ge=0)


class ReferenceDraft(BaseModel):
    reference_answer: str = ""
    working: str | None = None
    correct_option: str | None = None
    numeric_answer: float | None = None
    unit: str | None = None
    acceptable_alternatives: list[str] = []
    common_misconceptions: list[str] = []
    rubric_mode: str = "all"
    rubric: list[RubricItem] = []
    uncertain: bool = False
    uncertainty_reason: str | None = ""

    @field_validator("rubric_mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        return v if v in ("all", "pool") else "all"


class GeneratedQuestion(ReferenceDraft):
    question_text: str = Field(min_length=10)
    question_type: str = "short_answer"
    options: dict[str, str] | None = None
    difficulty: str | None = "medium"
    marks: float = Field(gt=0, le=50)
    topic: str | None = None
    learning_objective: str | None = ""

    @field_validator("question_type")
    @classmethod
    def _qt(cls, v: str) -> str:
        v = v.strip().lower().replace(" ", "_").replace("-", "_")
        aliases = {"mcq": "multiple_choice", "multiple_choice_question": "multiple_choice", "short": "short_answer",
                   "structured_question": "structured", "calculations": "calculation", "problem": "problem_solving"}
        v = aliases.get(v, v)
        return v if v in QUESTION_TYPES else "short_answer"


class GeneratedBatch(BaseModel):
    questions: list[GeneratedQuestion]


def _next_version(session: Session, model, qid: str) -> int:  # noqa: ANN001
    return int(session.scalar(select(func.max(model.version)).where(model.question_id == qid)) or 0) + 1


def save_answer_and_rubric(session: Session, q: Question, draft: ReferenceDraft, source: str, by: str | None) -> None:
    session.add(ReferenceAnswer(
        question_id=q.id, version=_next_version(session, ReferenceAnswer, q.id), answer_text=draft.reference_answer,
        working=draft.working, alternatives=draft.acceptable_alternatives, misconceptions=draft.common_misconceptions,
        correct_option=(draft.correct_option or None), numeric_answer=draft.numeric_answer, unit=draft.unit,
        source=source, generated_by=by, is_official=False, reviewed=False,
    ))
    if draft.rubric:
        total = q.marks or sum(r.marks for r in draft.rubric)
        session.add(MarkingRubric(
            question_id=q.id, version=_next_version(session, MarkingRubric, q.id),
            criteria=[{"id": f"c{i + 1}", "description": r.description, "marks": r.marks} for i, r in enumerate(draft.rubric)],
            total_marks=total, mode=draft.rubric_mode, source=source, generated_by=by, reviewed=False,
        ))


# ----------------------------------------------------------------- Workflow B: exam papers
def import_exam_questions(session: Session, doc_id: str) -> dict[str, Any]:
    doc = session.get(Document, doc_id)
    if not doc:
        raise ValueError("Document not found")
    cls = current_classification(doc)
    perm = check_benchmark_use(doc.provenance, "extraction")
    if not perm["allowed"]:
        audit(session, "dataset.exam_import.blocked", "document", doc_id, reason=perm["reason"])
        raise PermissionError(perm["reason"])
    pages = [(p.page_number, p.text) for p in doc.pages]
    if not pages or not any(t.strip() for _, t in pages):
        raise ValueError("Document has no extracted text. Run extraction/OCR first.")
    extracted = extract_questions(pages)
    created = skipped = 0
    for eq in extracted:
        exists = session.scalar(select(Question.id).where(
            Question.source_document_id == doc_id, Question.question_number == eq.number,
            Question.question_text == eq.text,
            (Question.exam_year.is_(None) if eq.year is None else Question.exam_year == eq.year),
        ))
        if exists:
            skipped += 1
            continue
        flags = list(eq.flags)
        main, sub = _split_number(eq.number)
        q = Question(
            origin="exam_extracted", source_document_id=doc_id, source_pages=eq.pages,
            question_number=eq.number, section=eq.section, stem_context=eq.stem, question_text=eq.text,
            question_type=eq.question_type, options=eq.options, marks=eq.marks, marks_source=eq.marks_source,
            subject=cls.subject if cls else None, level=cls.level if cls else None, exam_year=eq.year or (cls.exam_year if cls else None),
            has_diagram=eq.has_diagram, status="PENDING_REVIEW", flags=flags,
            auto_scorable=not eq.has_diagram,
            source_passage=(eq.paper_label or None),
            record_label=RECORD_LABELS["exam_extracted"], form=cls.level if cls else None,
            exam_board=cls.exam_board if cls else None, paper_number=cls.paper_number if cls else None,
            exam_session=_session_of(eq.paper_label), subquestion_number=sub,
            visual_refs=sorted({m.group(0).strip() for m in FIGURE_RE.finditer((eq.stem or "") + " " + eq.text)}),
            content_hash=content_hash(eq.text), verification_status="unverified",
        )
        session.add(q)
        created += 1
    session.flush()
    validate_all(session, [q.id for q in session.scalars(select(Question).where(Question.source_document_id == doc_id))])
    audit(session, "dataset.exam_import", "document", doc_id, created=created, skipped=skipped, permission=perm["reason"])
    return {"created": created, "skipped_existing": skipped, "permission_note": perm["reason"]}


_SESSION_RE = re.compile(r"\b(november|june|october|march|specimen|nov|jun)\b", re.I)


def _session_of(label: str | None) -> str | None:
    m = _SESSION_RE.search(label or "")
    if not m:
        return None
    v = m.group(1).lower()
    return {"nov": "November", "jun": "June"}.get(v, v.capitalize())


def _split_number(number: str | None) -> tuple[str | None, str | None]:
    """'3(b)(ii)' -> ('3', '(b)(ii)'). The sub-question part is kept exactly as printed."""
    if not number:
        return None, None
    m = re.match(r"^\s*(\d+)\s*(.*)$", number)
    if not m:
        return number, None
    return m.group(1), (m.group(2).strip() or None)


# ----------------------------------------------------------------- AI drafting
def _doc_external_flags(session: Session, doc_ids: list[str | None]) -> list[bool | None]:
    out = []
    for d in doc_ids:
        doc = session.get(Document, d) if d else None
        out.append(doc.provenance.external_processing_permitted if doc and doc.provenance else None)
    return out


# The former all-or-nothing jobs "dataset.generate_references" and "dataset.generate_from_textbook"
# were replaced by the resumable batch engine in dataset/batches.py (job "dataset.batch_run").


def select_passages(pages: list[ExtractedPage], max_chars: int = 6000) -> list[tuple[list[int], str]]:
    chunks: list[tuple[list[int], str]] = []
    cur_pages: list[int] = []
    buf = ""
    for p in pages:
        if not p.text.strip():
            continue
        if buf and len(buf) + len(p.text) > max_chars:
            chunks.append((cur_pages, buf))
            cur_pages, buf = [], ""
        cur_pages.append(p.page_number)
        buf += p.text + "\n"
    if buf.strip():
        chunks.append((cur_pages, buf[: max_chars * 2]))
    return chunks


# ----------------------------------------------------------------- human review
class ReviewError(Exception):
    pass


def review_question(session: Session, qid: str, decision: str, comment: str | None = None) -> Question:
    q = session.get(Question, qid)
    if not q:
        raise ReviewError("Question not found")
    if decision == "approve":
        q.validation = validate_question(session, q, list(session.scalars(select(Question).where(Question.subject == q.subject))))
        if q.validation.get("errors"):
            raise ReviewError("Resolve validation errors before approving: " + "; ".join(
                i["message"] for i in q.validation["issues"] if i["severity"] == "error"))
        ans, rub = latest_answer(session, qid), latest_rubric(session, qid)
        # Approval by a human marks the current answer/rubric as reviewed.
        if ans:
            ans.reviewed = True
        if rub:
            rub.reviewed = True
        q.status = "APPROVED"
        q.flags = [f for f in q.flags if f != "generated_unreviewed"]
        q.auto_scorable = q.auto_scorable and "ANSWER_UNCERTAIN" not in q.flags
    elif decision == "reject":
        q.status = "REJECTED"
    elif decision == "needs_revision":
        q.status = "NEEDS_REVISION"
    elif decision == "expert_review":
        q.flags = list(dict.fromkeys(q.flags + ["subject_expert_review"]))
        q.status = "PENDING_REVIEW"
    elif decision == "retire":
        q.status = "RETIRED"
    elif decision == "reopen":
        q.status = "PENDING_REVIEW"
    elif decision == "visual_reviewed":
        # The reviewer checked the original paper and transcribed what the diagram/table shows into the
        # question's shared context, so an answer can now be drafted from complete information.
        if not (comment or "").strip():
            raise ReviewError("Describe what you checked in the original paper (and transcribe the visual into the question context)")
        q.flags = [f for f in q.flags if f not in ("NEEDS_SOURCE_VISUAL_REVIEW", "QUESTION_INCOMPLETE")] + ["VISUAL_TRANSCRIBED"]
        q.status = "PENDING_REVIEW"
    elif decision == "clear_uncertain":
        if not (comment or "").strip():
            raise ReviewError("Say how the answer was checked")
        q.flags = [f for f in q.flags if f != "ANSWER_UNCERTAIN"]
    else:
        raise ReviewError(f"Unknown decision {decision}")
    session.add(ReviewDecision(question_id=qid, decision=decision, comment=comment))
    audit(session, f"question.{decision}", "question", qid, comment=comment)
    return q


def edit_question(session: Session, qid: str, patch: dict[str, Any]) -> Question:
    q = session.get(Question, qid)
    if not q:
        raise ReviewError("Question not found")
    editable = {"question_text", "question_type", "options", "marks", "subject", "topic", "level", "difficulty", "language",
                "learning_objective", "objective_verified", "exam_year", "has_diagram", "auto_scorable", "stem_context", "section",
                "subtopic", "form", "exam_board", "exam_session", "paper_number", "subquestion_number", "visual_refs"}
    changed = {}
    for k, v in patch.items():
        if k in editable and getattr(q, k) != v:
            changed[k] = v
            setattr(q, k, v)
    if "marks" in changed:
        q.marks_source = "manual"
        rub = latest_rubric(session, qid)
        if rub and rub.total_marks == 0 and q.marks:
            q.flags = [f for f in q.flags if f != "MARKS_NOT_PRINTED"]
    if "question_text" in changed:
        q.content_hash = content_hash(q.question_text)
    if changed:
        q.revision += 1
        if q.status == "APPROVED":
            q.status = "PENDING_REVIEW"  # an approved question must be re-approved after edits
        session.add(ReviewDecision(question_id=qid, decision="edit", comment=", ".join(changed)))
        audit(session, "question.edit", "question", qid, fields=list(changed))
    session.flush()
    q.validation = validate_question(session, q, list(session.scalars(select(Question).where(Question.subject == q.subject))))
    return q


def save_manual_answer(session: Session, qid: str, data: dict[str, Any]) -> None:
    q = session.get(Question, qid)
    if not q:
        raise ReviewError("Question not found")
    draft = ReferenceDraft.model_validate(data)
    official_doc = data.get("official_scheme_document_id")
    source = "manual"
    if official_doc:
        sd = session.get(Document, official_doc)
        cls = current_classification(sd) if sd else None
        if not sd or not cls or cls.doc_type != "marking_scheme":
            raise ReviewError("The referenced document is not classified as a marking scheme")
        perm = check_local_operation(sd.provenance, "question_extraction")
        if not perm["allowed"] or perm["flagged"]:
            raise ReviewError("Using this official marking scheme is not confirmed as permitted. Update its permission record first.")
        source = "official_scheme"
    save_answer_and_rubric(session, q, draft, source, "human")
    session.flush()
    if source == "official_scheme":
        ra = latest_answer(session, qid)
        assert ra is not None
        ra.is_official = True
        q.flags = list(dict.fromkeys(q.flags + ["official_scheme_attached"]))
    q.flags = [f for f in q.flags if f not in ("ANSWER_UNCERTAIN", "MARKS_NOT_PRINTED")] if not draft.uncertain else q.flags
    if q.status == "APPROVED":
        q.status = "PENDING_REVIEW"
    q.validation = validate_question(session, q, list(session.scalars(select(Question).where(Question.subject == q.subject))))
    audit(session, "question.answer_saved", "question", qid, source=source)
