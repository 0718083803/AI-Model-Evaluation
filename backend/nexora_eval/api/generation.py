"""Dataset Studio generation with free local models: batches, settings, resources, comparison."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..dataset import batches as gb
from ..db import get_session
from ..documents.service import check_benchmark_use, current_classification
from ..modellab import service as ms
from ..modellab.resources import resource_snapshot
from ..orm import Document, GenerationBatch, LLMModel, ProviderConfig, Question, QuestionVerification
from ..secrets import has_secret
from ..providers.llamacpp import loaded_models
from .common import bad, not_found, row

router = APIRouter(prefix="/api/generation")


@router.get("/defaults")
def defaults() -> dict[str, Any]:
    return {"settings": gb.GenerationSettings().model_dump(),
            "notes": {"n_ctx": "Context is capped at the model's own limit.",
                      "seed": "Ignored by runtimes that do not support seeds; recorded either way.",
                      "batch_size": "Passages/questions processed per run; the batch pauses after this many."}}


@router.get("/models")
def models(n_ctx: int = 4096, s: Session = Depends(get_session)) -> dict[str, Any]:
    """Installed local models usable for generation, with a live resource assessment."""
    out = []
    params = gb.GenerationSettings(n_ctx=n_ctx).runtime_params(None)[0]
    for m in s.scalars(select(LLMModel).order_by(LLMModel.name)):
        if m.runtime not in ("llamacpp_server", "ollama", "mock") or m.verification_status in ("retired", "unsupported_format"):
            continue
        mf = ms.model_file(m)
        a = ms.model_start_assessment(m, params) if m.runtime == "llamacpp_server" and mf else {"allowed": m.runtime != "llamacpp_server"}
        out.append({"id": m.id, "name": m.name, "runtime": m.runtime, "quantization": m.quantization, "licence": m.licence,
                    "context_length": m.context_length, "parameter_count": m.parameter_count,
                    "verification_status": m.verification_status, "size_bytes": mf.size_bytes if mf else None,
                    "sha256": mf.sha256 if mf else None, "is_dry_run": m.runtime == "mock",
                    "usable": m.verification_status in ("test_prompt_ok", "load_ok", "metadata_ok") or m.runtime != "llamacpp_server",
                    "resources": a})
    for p in s.scalars(select(ProviderConfig).where(ProviderConfig.kind.in_(["anthropic", "openai_compat"]))):
        out.append({"provider_config_id": p.id, "id": f"provider:{p.id}", "name": p.name, "runtime": p.kind,
                    "model_name": p.model_name, "is_external": p.is_external, "effort": (p.extra or {}).get("effort"),
                    "api_key_configured": has_secret(p.api_key_ref) if p.api_key_ref else False,
                    "external_ai_enabled": get_settings().external_ai_enabled, "usable": True,
                    "resources": {"allowed": True}, "is_dry_run": False})
    return {"models": out, "loaded": loaded_models.status()}


@router.get("/resources")
def resources() -> dict[str, Any]:
    return {**resource_snapshot(loaded_models.owned_pid(), str(get_settings().resolved_models_dir())), "loaded": loaded_models.status()}


@router.get("/sources")
def sources(workflow: str = "textbook", s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    """Documents with their permission status and eligibility for the workflow."""
    want = {"textbook": ("textbook", "teacher_notes", "study_guide", "revision_material", "other_educational", "syllabus"),
            "exam": ("exam_paper",)}.get(workflow)
    if want is None:
        raise bad("workflow must be textbook or exam")
    use = "adaptation" if workflow == "textbook" else "extraction"
    out = []
    for d in s.scalars(select(Document).order_by(Document.filename)):
        cls = current_classification(d)
        if not cls or cls.doc_type not in want or d.duplicate_of:
            continue
        perm = check_benchmark_use(d.provenance, use)
        n_q = s.query(Question).filter(Question.source_document_id == d.id).count()
        out.append({"id": d.id, "filename": d.filename, "doc_type": cls.doc_type, "subject": cls.subject, "level": cls.level,
                    "exam_year": cls.exam_year, "paper_number": cls.paper_number, "exam_board": cls.exam_board,
                    "page_count": d.page_count, "review_status": d.review_status, "extraction_status": d.extraction_status,
                    "permission_status": d.provenance.permission_status if d.provenance else "UNKNOWN",
                    "eligible": perm["allowed"] and d.extraction_status in ("extracted", "partial"), "permission": perm,
                    "questions": n_q})
    return out


class TextbookIn(BaseModel):
    document_id: str
    subject: str | None = None
    form: str | None = None
    topic: str | None = None
    chapter: str | None = None
    topic_keyword: str | None = None
    page_from: int | None = None
    page_to: int | None = None
    language: str = "English"
    settings: dict[str, Any] = {}
    start: bool = True


@router.post("/textbook/preview")
def textbook_preview(body: TextbookIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        out = gb.preview_textbook(s, body.model_dump())
        st = gb.GenerationSettings.model_validate(body.settings or {})
        if st.provider_config_id:
            snap = gb._resolve_model(s, st)
            out["cost_estimate"] = gb.cost_estimate(snap, "textbook", [p["chars"] for p in out["passages"]], st)
        return out
    except (gb.BatchError, ValueError) as e:
        raise bad(str(e)) from e


@router.post("/textbook")
def textbook(body: TextbookIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        b = gb.create_textbook_batch(s, body.model_dump())
        jid = gb.start_batch(s, b.id) if body.start else None
    except PermissionError as e:
        raise bad(f"Blocked by document permissions: {e}") from e
    except (gb.BatchError, ValueError) as e:
        raise bad(str(e)) from e
    return {"batch_id": b.id, "job_id": jid, "passages": len(b.chunks), "cost_estimate": gb.batch_estimate(s, b)}


class AnswersIn(BaseModel):
    question_ids: list[str] = []
    document_id: str | None = None
    settings: dict[str, Any] = {}
    start: bool = True


@router.post("/exam-answers")
def exam_answers(body: AnswersIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        b = gb.create_answer_batch(s, body.model_dump())
        runnable = any(c.status == "pending" for c in b.chunks)
        jid = gb.start_batch(s, b.id) if body.start and runnable else None
    except (gb.BatchError, ValueError) as e:
        raise bad(str(e)) from e
    return {"batch_id": b.id, "job_id": jid, "questions": len(b.chunks), "cost_estimate": gb.batch_estimate(s, b),
            "blocked": [{"question_id": c.question_id, "reason": c.error} for c in b.chunks if c.status == "blocked"]}


class VerifyIn(BaseModel):
    question_ids: list[str]
    settings: dict[str, Any]
    start: bool = True


class BulkIn(BaseModel):
    workflow: str  # textbook | exam
    document_ids: list[str] = []  # empty = every eligible document of that kind
    settings: dict[str, Any]
    language: str = "English"
    start: bool = False  # default: create and estimate first; start after the user has seen the cost


@router.post("/bulk")
def bulk(body: BulkIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    """One batch per eligible document (textbooks -> new questions; exam papers -> proposed answers)."""
    if body.workflow not in ("textbook", "exam"):
        raise bad("workflow must be textbook or exam")
    srcs = [d for d in sources(body.workflow, s) if d["eligible"] and (not body.document_ids or d["id"] in body.document_ids)]
    if body.workflow == "exam":
        srcs = [d for d in srcs if d["questions"]]
    made, skipped = [], []
    for d in srcs:
        try:
            if body.workflow == "textbook":
                b = gb.create_textbook_batch(s, {"document_id": d["id"], "language": body.language, "settings": body.settings})
            else:
                b = gb.create_answer_batch(s, {"document_id": d["id"], "settings": body.settings})
            s.flush()
            made.append({"batch_id": b.id, "document": d["filename"], "items": len(b.chunks), "estimate": gb.batch_estimate(s, b)})
        except (gb.BatchError, ValueError, PermissionError) as e:
            skipped.append({"document": d["filename"], "reason": str(e)})
    jobs = []
    if body.start:
        for m in made:
            try:
                jobs.append(gb.start_batch(s, m["batch_id"]))
            except gb.BatchError as e:
                skipped.append({"document": m["document"], "reason": str(e)})
    ests = [m["estimate"] for m in made if m["estimate"]]
    total = {"usd_low": round(sum(e["usd_low"] for e in ests), 2), "usd_high": round(sum(e["usd_high"] for e in ests), 2)} if ests else None
    return {"batches": made, "skipped": skipped, "jobs": jobs, "total_estimate": total,
            "started": bool(body.start), "items": sum(m["items"] for m in made)}


@router.post("/batches/start-many")
def start_many(body: dict[str, list[str]], s: Session = Depends(get_session)) -> dict[str, Any]:
    out = []
    for bid in body.get("batch_ids", []):
        try:
            out.append({"batch_id": bid, "job_id": gb.start_batch(s, bid)})
        except gb.BatchError as e:
            out.append({"batch_id": bid, "error": str(e)})
    return {"started": out}


@router.post("/verify")
def verify(body: VerifyIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        b = gb.create_verification_batch(s, body.model_dump())
        jid = gb.start_batch(s, b.id) if body.start and any(c.status == "pending" for c in b.chunks) else None
    except (gb.BatchError, ValueError) as e:
        raise bad(str(e)) from e
    return {"batch_id": b.id, "job_id": jid}


@router.get("/batches")
def list_batches(kind: str = "", document_id: str = "", s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    q = select(GenerationBatch).order_by(GenerationBatch.created_at.desc())
    if kind:
        q = q.where(GenerationBatch.kind == kind)
    if document_id:
        q = q.where(GenerationBatch.document_id == document_id)
    return [gb.batch_view(s, b, with_chunks=False) for b in s.scalars(q.limit(100))]


@router.get("/batches/{bid}")
def get_batch(bid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    b = s.get(GenerationBatch, bid)
    if not b:
        raise not_found("Batch")
    return gb.batch_view(s, b)


@router.post("/batches/{bid}/{action}")
def batch_action(bid: str, action: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        if action == "resume":
            return {"job_id": gb.start_batch(s, bid)}
        if action == "retry-failed":
            return {"job_id": gb.start_batch(s, bid, retry_failed=True)}
        if action == "pause":
            gb.pause_batch(s, bid)
            return {"ok": True}
        if action == "cancel":
            gb.cancel_batch(s, bid)
            return {"ok": True}
    except gb.BatchError as e:
        raise bad(str(e)) from e
    raise bad("action must be resume, retry-failed, pause or cancel")


@router.get("/questions/{qid}/verifications")
def verifications(qid: str, s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return [row(v) for v in s.scalars(select(QuestionVerification).where(QuestionVerification.question_id == qid)
                                      .order_by(QuestionVerification.created_at.desc()))]


@router.get("/comparison")
def comparison(s: Session = Depends(get_session)) -> dict[str, Any]:
    return {"rows": gb.generation_model_comparison(s),
            "note": "Dataset-generation performance only. It says nothing about how good a model is as a student tutor; "
                    "use the Evaluation Centre for that. Dry-run (mock) rows are not model performance."}


@router.get("/catalogue")
def catalogue(include_incomplete: bool = False) -> dict[str, Any]:
    """Candidate free models, assessed live from Hugging Face metadata (nothing is downloaded).
    Files without enough information for a responsible choice (licence, size, checksum,
    quantisation, architecture) are hidden unless include_incomplete is set."""
    import httpx

    from ..modellab import hf

    st = get_settings()
    if not st.huggingface_enabled:
        raise bad("Hugging Face discovery is disabled in Settings")
    out, errors = [], []
    for repo in hf.CANDIDATE_REPOS:
        try:
            d = hf.model_details(repo)
        except (httpx.HTTPError, ValueError) as e:
            errors.append(f"{repo}: {e}")
            continue
        for f in d["files"]:
            a = hf.assess_catalogue_file(d, f, st.generation_defaults.n_ctx)
            if a["responsible_selection"] or include_incomplete:
                out.append({"repo_id": repo, "filename": f["filename"], "download_url": f["download_url"],
                            "revision": d.get("revision"), **a})
    return {"ok": bool(out) or not errors, "files": out, "errors": errors,
            "resources": resource_snapshot(loaded_models.owned_pid(), str(st.resolved_models_dir())),
            "note": "Downloads are never started automatically. Use Model Laboratory > Downloads after checking the estimate."}
