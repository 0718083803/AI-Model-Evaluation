from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_session
from ..documents.classify import DOC_TYPE_LABELS, DOC_TYPES
from ..documents.service import (add_document_root, allowed_document_roots, current_classification,
                                 remove_document_root, validate_root)
from ..jobs import submit
from ..orm import PERMISSION_STATES, Document, DocumentClassification, ExtractedPage, Question, audit
from .common import bad, not_found, row

router = APIRouter(prefix="/api/documents")


def _doc_out(d: Document, s: Session) -> dict[str, Any]:
    c = current_classification(d)
    out = row(d)
    out["classification"] = row(c) if c else None
    out["provenance"] = row(d.provenance, {"document_id"}) if d.provenance else None
    out["question_count"] = s.scalar(select(func.count(Question.id)).where(Question.source_document_id == d.id)) or 0
    return out


@router.get("/meta")
def meta() -> dict[str, Any]:
    return {"doc_types": [{"value": t, "label": DOC_TYPE_LABELS[t]} for t in DOC_TYPES], "permission_states": PERMISSION_STATES}


class ScanIn(BaseModel):
    root: str


@router.post("/scan")
def scan(body: ScanIn) -> dict[str, Any]:
    try:
        root = validate_root(body.root, require_allowed=True)
    except ValueError as e:
        raise bad(str(e)) from e
    jid = submit("documents.scan_and_process", {"root": str(root)}, resumable=True, message=f"Scanning {root}")
    return {"job_id": jid}


class RootIn(BaseModel):
    root: str


@router.get("/roots")
def roots() -> dict[str, Any]:
    return {"roots": get_settings().document_roots,
            "accessible": [str(p) for p in allowed_document_roots()]}


@router.post("/roots")
def add_root(body: RootIn) -> dict[str, Any]:
    """Explicitly permit a folder for scanning. This is the only way scanning gains access."""
    try:
        return {"roots": add_document_root(body.root)}
    except ValueError as e:
        raise bad(str(e)) from e


@router.delete("/roots")
def delete_root(root: str) -> dict[str, Any]:
    return {"roots": remove_document_root(root)}


@router.get("")
def list_docs(q: str = "", doc_type: str = "", review_status: str = "", subject: str = "", s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    stmt = select(Document).order_by(Document.filename)
    if q:
        stmt = stmt.where(Document.filename.ilike(f"%{q}%"))
    if review_status:
        stmt = stmt.where(Document.review_status == review_status)
    docs = [_doc_out(d, s) for d in s.scalars(stmt)]
    if doc_type:
        docs = [d for d in docs if (d["classification"] or {}).get("doc_type") == doc_type]
    if subject:
        docs = [d for d in docs if (d["classification"] or {}).get("subject") == subject]
    return docs


@router.get("/{doc_id}")
def get_doc(doc_id: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    d = s.get(Document, doc_id)
    if not d:
        raise not_found("Document")
    out = _doc_out(d, s)
    out["classification_history"] = [row(c) for c in d.classifications]
    out["pages"] = [{"page_number": p.page_number, "char_count": p.char_count, "method": p.method, "image_count": p.image_count,
                     "ocr_confidence": p.ocr_confidence} for p in d.pages]
    return out


@router.get("/{doc_id}/pages/{page}")
def get_page(doc_id: str, page: int, s: Session = Depends(get_session)) -> dict[str, Any]:
    p = s.scalar(select(ExtractedPage).where(ExtractedPage.document_id == doc_id, ExtractedPage.page_number == page))
    if not p:
        raise not_found("Page")
    return row(p)


@router.get("/{doc_id}/search")
def search_doc(doc_id: str, q: str = Query(..., min_length=2), s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    out = []
    for p in s.scalars(select(ExtractedPage).where(ExtractedPage.document_id == doc_id, ExtractedPage.text.ilike(f"%{q}%"))):
        i = p.text.lower().find(q.lower())
        out.append({"page_number": p.page_number, "snippet": p.text[max(0, i - 120) : i + 200]})
    return out


@router.get("/{doc_id}/file")
def original_file(doc_id: str, s: Session = Depends(get_session)) -> FileResponse:
    """Serves the original file read-only for in-browser viewing. Only registered paths inside their scanned folder are served."""
    d = s.get(Document, doc_id)
    if not d:
        raise not_found("Document")
    p = Path(d.path)
    try:
        p = p.resolve(strict=True)
        root = Path(d.library_root).resolve() if d.library_root else None
    except OSError:
        raise not_found("Original file")
    if not p.is_file() or root is None or not (p == root or root in p.parents):
        raise not_found("Original file")
    media = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".txt": "text/plain",
             ".md": "text/plain", ".csv": "text/plain"}.get(d.ext, "application/octet-stream")
    return FileResponse(p, media_type=media, filename=d.filename, content_disposition_type="inline")


class ClassificationIn(BaseModel):
    doc_type: str
    title: str | None = None
    subject: str | None = None
    level: str | None = None
    exam_board: str | None = None
    exam_year: int | None = None
    paper_number: str | None = None
    publisher: str | None = None
    author: str | None = None
    language: str | None = None


@router.put("/{doc_id}/classification")
def set_classification(doc_id: str, body: ClassificationIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    d = s.get(Document, doc_id)
    if not d:
        raise not_found("Document")
    if body.doc_type not in DOC_TYPES:
        raise bad("Unknown document type")
    data = body.model_dump()
    s.add(DocumentClassification(document_id=doc_id, method="manual", confidence=1.0,
                                 field_confidence={k: 1.0 for k, v in data.items() if v is not None}, evidence={"manual": True}, **data))
    audit(s, "document.classify_manual", "document", doc_id, **{k: v for k, v in data.items() if v is not None})
    s.flush()
    s.refresh(d)
    return _doc_out(d, s)


class ProvenanceIn(BaseModel):
    original_source: str | None = None
    acquisition_date: str | None = None
    licence: str | None = None
    permission_status: str = "UNKNOWN"
    allowed_usage: str | None = None
    extraction_permitted: bool | None = None
    adaptation_permitted: bool | None = None
    redistribution_permitted: bool | None = None
    external_processing_permitted: bool | None = None
    notes: str | None = None


@router.put("/{doc_id}/provenance")
def set_provenance(doc_id: str, body: ProvenanceIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    d = s.get(Document, doc_id)
    if not d or not d.provenance:
        raise not_found("Document")
    if body.permission_status not in PERMISSION_STATES:
        raise bad("Unknown permission status")
    for k, v in body.model_dump().items():
        setattr(d.provenance, k, v)
    d.provenance.review_status = "reviewed"
    audit(s, "document.provenance", "document", doc_id, **body.model_dump())
    return _doc_out(d, s)


class ReviewIn(BaseModel):
    decision: str  # approve | reject | reset


@router.post("/{doc_id}/review")
def review(doc_id: str, body: ReviewIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    d = s.get(Document, doc_id)
    if not d:
        raise not_found("Document")
    mapping = {"approve": "approved", "reject": "rejected", "reset": "pending"}
    if body.decision not in mapping:
        raise bad("decision must be approve, reject or reset")
    if body.decision == "approve" and not d.classifications:
        raise bad("Classify the document before approving it")
    d.review_status = mapping[body.decision]
    audit(s, f"document.{body.decision}", "document", doc_id)
    return _doc_out(d, s)


class BulkReviewIn(BaseModel):
    ids: list[str]
    decision: str


@router.post("/bulk-review")
def bulk_review(body: BulkReviewIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    n = 0
    for i in body.ids:
        review(i, ReviewIn(decision=body.decision), s)
        n += 1
    return {"updated": n}


class ReprocessIn(BaseModel):
    ids: list[str]


@router.post("/reprocess")
def reprocess(body: ReprocessIn) -> dict[str, Any]:
    return {"job_id": submit("documents.reprocess", {"document_ids": body.ids}, resumable=True)}


@router.get("/subjects/list")
def subjects(s: Session = Depends(get_session)) -> list[str]:
    vals = set(x for x in s.scalars(select(DocumentClassification.subject)) if x)
    vals |= set(x for x in s.scalars(select(Question.subject)) if x)
    return sorted(vals)

