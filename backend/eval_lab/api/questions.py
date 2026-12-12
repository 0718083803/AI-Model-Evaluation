from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..dataset.service import ReviewError, edit_question, import_exam_questions, review_question, save_manual_answer
from ..config import get_settings
from ..dataset import batches as gb
from ..dataset import exchange
from ..dataset.validation import validate_all
from ..db import get_session
from ..jobs import submit
from ..orm import HUMAN_REVIEW_STATUS, QUESTION_STATUSES, QUESTION_TYPES, Document, QuestionVerification, ExtractedPage, MarkingRubric, Question, ReferenceAnswer, ReviewDecision
from .common import bad, not_found, row

router = APIRouter(prefix="/api/questions")


@router.get("/meta")
def meta() -> dict[str, Any]:
    return {"statuses": QUESTION_STATUSES, "types": QUESTION_TYPES}


@router.get("")
def list_questions(status: str = "", subject: str = "", origin: str = "", document_id: str = "", q: str = "", flag: str = "",
                   has_errors: bool | None = None, limit: int = 500, offset: int = 0, s: Session = Depends(get_session)) -> dict[str, Any]:
    stmt = select(Question)
    if status:
        stmt = stmt.where(Question.status.in_(status.split(",")))
    if subject:
        stmt = stmt.where(Question.subject == subject)
    if origin:
        stmt = stmt.where(Question.origin == origin)
    if document_id:
        stmt = stmt.where(Question.source_document_id == document_id)
    if q:
        stmt = stmt.where(Question.question_text.ilike(f"%{q}%"))
    items = list(s.scalars(stmt.order_by(Question.source_document_id, Question.exam_year, Question.created_at)))
    if flag:
        items = [x for x in items if flag in (x.flags or [])]
    if has_errors is not None:
        items = [x for x in items if bool((x.validation or {}).get("errors")) == has_errors]
    total = len(items)
    docs = {d.id: d.filename for d in s.scalars(select(Document))}
    out = []
    for x in items[offset : offset + limit]:
        d = row(x, {"source_passage"})
        d["source_filename"] = docs.get(x.source_document_id)
        d["has_answer"] = bool(s.scalar(select(func.count(ReferenceAnswer.id)).where(ReferenceAnswer.question_id == x.id)))
        out.append(d)
    return {"total": total, "items": out}


@router.get("/export/{fmt}")
def export_dataset(fmt: str, status: str = "", subject: str = "", origin: str = "", record_label: str = "",
                   document_id: str = "", s: Session = Depends(get_session)) -> Response:
    """Download questions with their latest answers, rubrics and provenance (jsonl, json or csv)."""
    if fmt not in exchange.EXPORT_FORMATS:
        raise bad(f"format must be one of {', '.join(exchange.EXPORT_FORMATS)}")
    recs = exchange.export_questions(s, status=status, subject=subject, origin=origin, record_label=record_label,
                                     document_id=document_id)
    body, media = exchange.serialise(recs, fmt)
    from ..orm import audit

    audit(s, "questions.export", "question", None, fmt=fmt, count=len(recs), status=status, subject=subject)
    name = "education_dataset" + (f"_{subject.replace(' ', '_')}" if subject else "") + (f"_{status.split(',')[0].lower()}" if status else "")
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}.{fmt}"'})


@router.post("/import-json")
def import_json(body: exchange.ImportRequest, s: Session = Depends(get_session)) -> dict[str, Any]:
    """Add externally written questions + answers as drafts awaiting human review."""
    return exchange.import_questions(s, body)


@router.get("/{qid}")
def get_question(qid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    x = s.get(Question, qid)
    if not x:
        raise not_found("Question")
    out = row(x)
    out["answers"] = [row(a) for a in s.scalars(select(ReferenceAnswer).where(ReferenceAnswer.question_id == qid).order_by(ReferenceAnswer.version.desc()))]
    out["rubrics"] = [row(r) for r in s.scalars(select(MarkingRubric).where(MarkingRubric.question_id == qid).order_by(MarkingRubric.version.desc()))]
    out["reviews"] = [row(r) for r in s.scalars(select(ReviewDecision).where(ReviewDecision.question_id == qid).order_by(ReviewDecision.created_at.desc()))]
    doc = s.get(Document, x.source_document_id) if x.source_document_id else None
    out["source_document"] = {"id": doc.id, "filename": doc.filename, "ext": doc.ext} if doc else None
    out["human_review_status"] = HUMAN_REVIEW_STATUS.get(x.status, x.status)
    out["verifications"] = [row(v) for v in s.scalars(select(QuestionVerification).where(QuestionVerification.question_id == qid)
                                                      .order_by(QuestionVerification.created_at.desc()))]
    if doc:
        from ..benchmarks.service import source_permission

        out["source_permission"] = source_permission(s, x)
        out["source_document"]["permission_status"] = doc.provenance.permission_status if doc.provenance else "UNKNOWN"
    out["source_page_texts"] = [
        {"page_number": p.page_number, "text": p.text}
        for p in s.scalars(select(ExtractedPage).where(ExtractedPage.document_id == x.source_document_id,
                                                       ExtractedPage.page_number.in_(x.source_pages or [])))
    ] if doc else []
    return out


class ManualQuestionIn(BaseModel):
    question_text: str
    question_type: str = "short_answer"
    options: dict[str, str] | None = None
    marks: float
    subject: str
    topic: str | None = None
    level: str | None = None
    difficulty: str | None = None
    language: str = "English"


@router.post("")
def create_manual(body: ManualQuestionIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    if body.question_type not in QUESTION_TYPES:
        raise bad("Unknown question type")
    x = Question(origin="manual", status="DRAFT", marks_source="manual", **body.model_dump())
    s.add(x)
    s.flush()
    validate_all(s, [x.id])
    return row(x)


class ImportExamIn(BaseModel):
    document_id: str


@router.post("/import-exam")
def import_exam(body: ImportExamIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        return import_exam_questions(s, body.document_id)
    except PermissionError as e:
        raise bad(f"Blocked by document permissions: {e}") from e
    except ValueError as e:
        raise bad(str(e)) from e


class GenerateIn(BaseModel):
    document_id: str
    count: int = 5
    page_from: int | None = None
    page_to: int | None = None
    topic: str | None = None
    subject: str | None = None
    level: str | None = None
    question_types: list[str] | None = None
    difficulty: str | None = None
    language: str = "English"
    target_benchmark_version_id: str | None = None
    model_id: str | None = None  # an installed local model; otherwise the configured generator role


def _legacy_settings(model_id: str | None, role_setting: str) -> dict[str, Any]:
    if model_id:
        return {"model_id": model_id}
    pid = getattr(get_settings(), role_setting)
    if not pid:
        raise bad("Select a local model (or configure the AI role in Settings)")
    return {"provider_config_id": pid}


@router.post("/generate-from-textbook")
def generate(body: GenerateIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    """Compatibility endpoint: creates a resumable textbook generation batch (see /api/generation)."""
    if not 1 <= body.count <= 200:
        raise bad("count must be 1-200")
    if body.question_types and any(t not in QUESTION_TYPES for t in body.question_types):
        raise bad("Unknown question type")
    st = _legacy_settings(body.model_id, "generator_provider_id")
    if body.question_types:
        st["question_type_distribution"] = {t: 1.0 for t in body.question_types}
    try:
        b = gb.create_textbook_batch(s, {"document_id": body.document_id, "subject": body.subject, "form": body.level,
                                         "topic": body.topic, "topic_keyword": body.topic, "page_from": body.page_from,
                                         "page_to": body.page_to, "language": body.language, "settings": st})
        per = b.config["settings"]["questions_per_passage"]
        keep = max(1, -(-body.count // per))
        for c in b.chunks[keep:]:
            s.delete(c)
        s.flush()
        s.refresh(b)
        return {"job_id": gb.start_batch(s, b.id), "batch_id": b.id}
    except PermissionError as e:
        raise bad(f"Blocked by document permissions: {e}") from e
    except (gb.BatchError, ValueError) as e:
        raise bad(str(e)) from e


class IdsIn(BaseModel):
    question_ids: list[str]
    model_id: str | None = None


@router.post("/generate-references")
def gen_refs(body: IdsIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    """Compatibility endpoint: creates a resumable answer-generation batch (see /api/generation)."""
    if not body.question_ids:
        raise bad("No questions selected")
    try:
        b = gb.create_answer_batch(s, {"question_ids": body.question_ids,
                                       "settings": _legacy_settings(body.model_id, "reference_provider_id")})
        if not any(c.status == "pending" for c in b.chunks):
            return {"job_id": None, "batch_id": b.id, "blocked": [c.error for c in b.chunks]}
        return {"job_id": gb.start_batch(s, b.id), "batch_id": b.id}
    except (gb.BatchError, ValueError) as e:
        raise bad(str(e)) from e


@router.post("/validate")
def validate(body: IdsIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    return {"validated": validate_all(s, body.question_ids or None)}


@router.patch("/{qid}")
def patch_question(qid: str, patch: dict[str, Any], s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        return row(edit_question(s, qid, patch))
    except ReviewError as e:
        raise bad(str(e)) from e


@router.put("/{qid}/answer")
def put_answer(qid: str, data: dict[str, Any], s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        save_manual_answer(s, qid, data)
    except ReviewError as e:
        raise bad(str(e)) from e
    except Exception as e:
        raise bad(f"Invalid answer/rubric: {e}") from e
    return get_question(qid, s)


class ReviewIn(BaseModel):
    decision: str
    comment: str | None = None
    model_id: str | None = None  # for "regenerate"


@router.post("/{qid}/review")
def review(qid: str, body: ReviewIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    if body.decision == "regenerate":
        try:
            b = gb.create_answer_batch(s, {"question_ids": [qid], "settings": _legacy_settings(body.model_id, "reference_provider_id")})
            s.add(ReviewDecision(question_id=qid, decision="regenerate", comment=body.comment))
            if b.chunks and b.chunks[0].status == "blocked":
                return {"job_id": None, "batch_id": b.id, "blocked": b.chunks[0].error}
            return {"job_id": gb.start_batch(s, b.id), "batch_id": b.id}
        except (gb.BatchError, ValueError) as e:
            raise bad(str(e)) from e
    try:
        return row(review_question(s, qid, body.decision, body.comment))
    except ReviewError as e:
        raise bad(str(e)) from e


class BulkReviewIn(BaseModel):
    question_ids: list[str]
    decision: str
    comment: str | None = None


@router.post("/bulk-review")
def bulk_review(body: BulkReviewIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    if body.decision == "approve":
        raise bad("Approval must be done one question at a time after inspecting the answer key")
    ok, errors = 0, []
    for qid in body.question_ids:
        try:
            review_question(s, qid, body.decision, body.comment)
            ok += 1
        except ReviewError as e:
            errors.append(f"{qid}: {e}")
    return {"updated": ok, "errors": errors}
