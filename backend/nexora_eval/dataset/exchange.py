"""Dataset export (JSONL / CSV / JSON) and import of externally written question sets.

Export carries each question with its latest reference answer and rubric, record label, provenance
(source document, pages, permission status), generation details and human review status, so a dataset
can be used outside the app or archived.

Import accepts question+answer sets written elsewhere (e.g. by a person or by Claude in a separate
session). Imported items are never auto-approved: they enter as PENDING_REVIEW drafts, are
deduplicated by content hash, checked against the source document's permission record, validated,
and labelled SYNTHETIC_BENCHMARK_QUESTION (written from a source) or MANUAL_QUESTION.
"""
from __future__ import annotations

import csv
import io
import json
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..documents.service import check_benchmark_use, current_classification
from ..orm import HUMAN_REVIEW_STATUS, QUESTION_TYPES, RECORD_LABELS, Document, ExtractedPage, Question, audit
from .service import GeneratedQuestion, save_answer_and_rubric
from .validation import content_hash, latest_answer, latest_rubric, structural_issues, validate_question, verbatim_overlap

EXPORT_FORMATS = ("jsonl", "json", "csv")
COPY_REJECT_OVERLAP = 0.6


def _record(session: Session, q: Question) -> dict[str, Any]:
    a, r = latest_answer(session, q.id), latest_rubric(session, q.id)
    doc = session.get(Document, q.source_document_id) if q.source_document_id else None
    return {
        "id": q.id, "record_label": q.record_label, "origin": q.origin,
        "review_status": HUMAN_REVIEW_STATUS.get(q.status, q.status), "status": q.status,
        "subject": q.subject, "form": q.form or q.level, "topic": q.topic, "subtopic": q.subtopic,
        "language": q.language, "difficulty": q.difficulty, "question_type": q.question_type,
        "question_number": q.question_number, "stem_context": q.stem_context, "question_text": q.question_text,
        "options": q.options, "marks": q.marks, "marks_source": q.marks_source, "auto_scorable": q.auto_scorable,
        "reference_answer": a.answer_text if a else None, "working": a.working if a else None,
        "correct_option": a.correct_option if a else None, "numeric_answer": a.numeric_answer if a else None,
        "unit": a.unit if a else None, "acceptable_alternatives": (a.alternatives or []) if a else [],
        "common_misconceptions": (a.misconceptions or []) if a else [],
        "answer_is_official": bool(a.is_official) if a else False,
        "rubric_mode": r.mode if r else None, "rubric": (r.criteria or []) if r else [],
        "flags": q.flags or [], "validation_errors": (q.validation or {}).get("errors", 0),
        "source": {"document": doc.filename if doc else None, "document_id": q.source_document_id,
                   "pages": q.source_pages, "exam_board": q.exam_board, "exam_year": q.exam_year,
                   "exam_session": q.exam_session, "paper_number": q.paper_number,
                   "permission_status": (doc.provenance.permission_status if doc and doc.provenance else None)},
        "generated_by": q.generated_by, "prompt_version": q.prompt_version, "generation_batch_id": q.generation_batch_id,
        "verification_status": q.verification_status, "revision": q.revision,
        "created_at": q.created_at.isoformat() if q.created_at else None,
    }


def export_questions(session: Session, *, status: str = "", subject: str = "", origin: str = "", record_label: str = "",
                     document_id: str = "", ids: list[str] | None = None) -> list[dict[str, Any]]:
    stmt = select(Question).order_by(Question.subject, Question.source_document_id, Question.created_at)
    if status:
        stmt = stmt.where(Question.status.in_([x for x in status.split(",") if x]))
    if subject:
        stmt = stmt.where(Question.subject == subject)
    if origin:
        stmt = stmt.where(Question.origin == origin)
    if record_label:
        stmt = stmt.where(Question.record_label == record_label)
    if document_id:
        stmt = stmt.where(Question.source_document_id == document_id)
    if ids:
        stmt = stmt.where(Question.id.in_(ids))
    return [_record(session, q) for q in session.scalars(stmt)]


CSV_COLUMNS = ["id", "record_label", "review_status", "subject", "form", "topic", "subtopic", "difficulty", "question_type",
               "question_number", "question_text", "options", "marks", "marks_source", "reference_answer", "working",
               "correct_option", "numeric_answer", "unit", "acceptable_alternatives", "rubric_mode", "rubric", "flags",
               "source_document", "source_pages", "permission_status", "generated_by", "answer_is_official"]


def to_csv(records: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_COLUMNS)
    for x in records:
        flat = {**x, "source_document": x["source"]["document"], "source_pages": x["source"]["pages"],
                "permission_status": x["source"]["permission_status"]}
        row = []
        for c in CSV_COLUMNS:
            v = flat.get(c)
            if c == "rubric":
                v = " | ".join(f"{i.get('marks')}: {i.get('description')}" for i in (v or []))
            elif isinstance(v, (list, dict)):
                v = json.dumps(v, ensure_ascii=False)
            row.append("" if v is None else v)
        w.writerow(row)
    return "﻿" + buf.getvalue()  # BOM so Excel opens UTF-8 correctly


def serialise(records: list[dict[str, Any]], fmt: str) -> tuple[str, str]:
    if fmt == "jsonl":
        return "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", "application/x-ndjson"
    if fmt == "json":
        return json.dumps({"questions": records, "count": len(records),
                           "note": "Answers are drafts unless review_status is 'approved'; answer keys are not official "
                                   "marking schemes unless answer_is_official is true."}, ensure_ascii=False, indent=2), "application/json"
    if fmt == "csv":
        return to_csv(records), "text/csv; charset=utf-8"
    raise ValueError(f"format must be one of {EXPORT_FORMATS}")


# ------------------------------------------------------------------------------------- import
class ImportItem(GeneratedQuestion):
    subject: str | None = None
    form: str | None = None
    subtopic: str | None = None
    source_document: str | None = None  # document id or exact filename
    source_pages: list[int] = []
    source_passage: str | None = None
    language: str | None = "English"


class ImportRequest(BaseModel):
    items: list[dict[str, Any]] = Field(min_length=1)
    generated_by: str = Field(min_length=3, max_length=300)  # who/what wrote the items; recorded on every question
    default_document: str | None = None


def _find_doc(session: Session, ref: str | None) -> Document | None:
    if not ref:
        return None
    d = session.get(Document, ref)
    return d or session.scalar(select(Document).where(Document.filename == ref, Document.duplicate_of.is_(None)))


def import_questions(session: Session, req: ImportRequest) -> dict[str, Any]:
    created, skipped = [], []
    for k, raw in enumerate(req.items):
        if not isinstance(raw, dict):
            skipped.append({"item": k, "reason": "not an object"})
            continue
        raw = {**raw}
        raw.setdefault("source_document", req.default_document)
        iss = [i for i in structural_issues(raw, question_types=QUESTION_TYPES) if i["severity"] == "error"]
        if iss:
            skipped.append({"item": k, "reason": "; ".join(i["message"] for i in iss)})
            continue
        try:
            it = ImportItem.model_validate(raw)
        except ValidationError as e:
            skipped.append({"item": k, "reason": str(e)[:300]})
            continue
        doc = _find_doc(session, it.source_document)
        if it.source_document and not doc:
            skipped.append({"item": k, "reason": f"source document not found: {it.source_document}"})
            continue
        if doc:
            perm = check_benchmark_use(doc.provenance, "adaptation")
            if not perm["allowed"]:
                skipped.append({"item": k, "reason": f"source permission: {perm['reason']}"})
                continue
        h = content_hash(it.question_text)
        if session.scalar(select(Question.id).where(Question.content_hash == h, Question.status.notin_(["REJECTED", "RETIRED"]))):
            skipped.append({"item": k, "reason": "duplicate of an existing question"})
            continue
        passage = it.source_passage
        if doc and not passage and it.source_pages:
            pages = session.scalars(select(ExtractedPage).where(ExtractedPage.document_id == doc.id,
                                                                ExtractedPage.page_number.in_(it.source_pages)))
            passage = "\n\n".join(p.text for p in pages)[:8000] or None
        if passage and verbatim_overlap(it.question_text, passage) >= COPY_REJECT_OVERLAP:
            skipped.append({"item": k, "reason": "question copies the source text verbatim"})
            continue
        if it.question_type == "multiple_choice" and (not it.options or len(it.options) < 3):
            it.question_type, it.options = "short_answer", None
        cls = current_classification(doc) if doc else None
        origin = "textbook_generated" if doc else "manual"
        q = Question(
            origin=origin, record_label=RECORD_LABELS[origin], source_document_id=doc.id if doc else None,
            source_pages=it.source_pages or None, source_passage=passage,
            question_text=it.question_text.strip(), question_type=it.question_type, options=it.options, marks=it.marks,
            marks_source="generated", subject=it.subject or (cls.subject if cls else None) or "Unknown",
            topic=it.topic, subtopic=it.subtopic, level=it.form or (cls.level if cls else None),
            form=it.form or (cls.level if cls else None), difficulty=(it.difficulty or "medium").lower(),
            language=it.language or "English", learning_objective=None, objective_verified=False,
            status="PENDING_REVIEW", generated_by=req.generated_by,
            flags=["generated_unreviewed", "imported"] + (["ANSWER_UNCERTAIN"] if it.uncertain else []),
            prompt_version="import-v1", generation_config={"import": {"generated_by": req.generated_by, "item": k}},
            verification_status="unverified", content_hash=h,
        )
        session.add(q)
        session.flush()
        save_answer_and_rubric(session, q, it, "imported", req.generated_by)
        session.flush()
        validate_question(session, q)
        created.append(q.id)
    audit(session, "questions.import", "question", None, created=len(created), skipped=len(skipped), by=req.generated_by)
    return {"created": len(created), "question_ids": created, "skipped": skipped}

