"""Controlled, resumable dataset generation with free local models.

One ``GenerationBatch`` is a run over many small ``GenerationChunk`` units:

* textbook      - one chunk per passage (page/paragraph references, never a whole book in one prompt)
* exam_answers  - one chunk per question (proposed answer + marking guide)
* verification  - one chunk per question (Stage C: a second model reviews the proposed answer)

Each chunk is committed as soon as it finishes, so a later failure never loses earlier results.
A batch can be paused, resumed, cancelled, and re-run for failed chunks only. Interrupted batches
are resumed by the job system after a restart (the job is resumable and chunks left "running" are
reset to "pending"). All batch jobs take the exclusive ``inference`` resource, so two generation
jobs or a generation job and an experiment never load models at the same time, and every model
start goes through the conservative resource gate (modellab/resources.py).
"""
from __future__ import annotations

import logging
import random
import re
import threading
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import GenerationDefaults, get_settings
from ..db import session_scope
from ..documents.service import check_benchmark_use, current_classification
from ..jobs import JobCancelled, JobContext, handler, request_cancel, submit
from ..modellab import service as ms
from ..modellab.resources import ResourceBlocked
from ..orm import (
    QUESTION_TYPES, RECORD_LABELS, Document, ExtractedPage, GenerationBatch, GenerationChunk, Job, LLMModel,
    ProviderConfig, Question, QuestionVerification, audit,
)
from ..providers import registry
from ..providers.base import ChatProvider, GenerationResult, ProviderCancelled
from ..providers.llamacpp import LlamaCppProvider, loaded_models
from . import prompts
from .service import GeneratedQuestion, ReferenceDraft, RubricItem, save_answer_and_rubric
from .validation import (
    DIFFICULTIES, content_hash, latest_answer, latest_rubric, placeholder_issues, structural_issues, validate_question,
    verbatim_overlap,
)

log = logging.getLogger(__name__)

#: Test hook: model_id -> provider. Lets deterministic tests use scripted mock models.
PROVIDER_OVERRIDES: dict[str, ChatProvider] = {}

VISUAL_WORDS = re.compile(r"\b(diagram|figure|fig\.?|table|graph|map|photograph|picture|chart|drawing|sketch)\b", re.I)
HEADING_RE = re.compile(r"^\s*((?:chapter|unit|topic|module|section|lesson)\s+\d+[a-z]?\b[^\n]{0,120})", re.I)
COPY_REJECT_OVERLAP = 0.6  # >= 60% of 8-word sequences copied verbatim: treated as copied, not stored


class BatchError(Exception):
    pass


class ChunkFailed(Exception):
    pass


# ------------------------------------------------------------------------------- settings
class GenerationSettings(BaseModel):
    """Complete, stored generation configuration. Safe defaults for a 0.5B-1B model on CPU."""

    model_id: str | None = None
    provider_config_id: str | None = None
    temperature: float = Field(0.3, ge=0, le=1.5)
    top_p: float = Field(0.9, gt=0, le=1)
    top_k: int | None = Field(40, ge=0)
    repeat_penalty: float = Field(1.1, ge=0.5, le=2.0)
    seed: int | None = 42
    max_tokens: int = Field(1024, ge=128, le=4096)
    n_ctx: int = Field(4096, ge=1024, le=32768)
    passage_chars: int = Field(3000, ge=600, le=12000)
    questions_per_passage: int = Field(2, ge=1, le=6)
    difficulty_distribution: dict[str, float] = {"easy": 0.4, "medium": 0.4, "hard": 0.2}
    question_type_distribution: dict[str, float] = {
        "short_answer": 0.3, "explanation": 0.2, "multiple_choice": 0.2, "application": 0.2, "definition": 0.1}
    #: passages/questions processed per run; the batch pauses after this many (resume to continue)
    batch_size: int = Field(20, ge=1, le=500)
    timeout_s: float = Field(300, ge=10, le=3600)
    release_model_after_batch: bool = True
    allow_foreign_runtime: bool = False
    #: stop (pause) the batch once the reported API cost reaches this many US dollars (external paid models)
    max_cost_usd: float | None = Field(None, ge=0)

    @field_validator("difficulty_distribution")
    @classmethod
    def _diff(cls, v: dict[str, float]) -> dict[str, float]:
        v = {k: float(x) for k, x in v.items() if k in ("easy", "medium", "hard") and float(x) > 0}
        if not v:
            raise ValueError("difficulty distribution needs at least one of easy/medium/hard")
        return v

    @field_validator("question_type_distribution")
    @classmethod
    def _types(cls, v: dict[str, float]) -> dict[str, float]:
        v = {k: float(x) for k, x in v.items() if float(x) > 0}
        bad = [k for k in v if k not in QUESTION_TYPES or k == "diagram"]
        if bad:
            raise ValueError(f"unsupported question types: {bad} (diagram questions need source visuals)")
        if not v:
            raise ValueError("question type distribution is empty")
        return v

    def runtime_params(self, model_ctx: int | None) -> tuple[GenerationDefaults, dict[str, Any]]:
        n_ctx = min(self.n_ctx, model_ctx) if model_ctx else self.n_ctx
        notes = {}
        if model_ctx and self.n_ctx > model_ctx:
            notes["n_ctx"] = f"reduced from {self.n_ctx} to the model's limit {model_ctx}"
        if self.max_tokens > n_ctx // 2:
            notes["max_tokens"] = f"reduced from {self.max_tokens} to {n_ctx // 2} (half the context)"
        p = GenerationDefaults(temperature=self.temperature, top_p=self.top_p, top_k=self.top_k, max_tokens=min(self.max_tokens, n_ctx // 2),
                               n_ctx=n_ctx, repeat_penalty=self.repeat_penalty, seed=self.seed,
                               n_gpu_layers=get_settings().generation_defaults.n_gpu_layers,
                               threads=get_settings().generation_defaults.threads,
                               batch_size=get_settings().generation_defaults.batch_size)
        return p, notes


class ExamAnswerDraft(ReferenceDraft):
    topic: str | None = None
    understanding: str | None = None
    final_answer: str | None = None
    ambiguities: list[str] = []
    assumptions: list[str] = []
    missing_information: list[str] = []
    confidence: float | None = None

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v: Any) -> float | None:
        try:
            return None if v is None else max(0.0, min(1.0, float(v)))
        except (TypeError, ValueError):
            return None

    @field_validator("ambiguities", "assumptions", "missing_information", mode="before")
    @classmethod
    def _lst(cls, v: Any) -> list[str]:
        if v is None:
            return []
        if isinstance(v, str):
            return [v] if v.strip() else []
        return [str(x) for x in v if str(x).strip()]


class VerifyDraft(BaseModel):
    your_answer: str | None = ""
    verdict: str = "uncertain"
    issues: list[str] = []
    rubric_ok: bool | None = None

    @field_validator("verdict")
    @classmethod
    def _v(cls, v: str) -> str:
        v = (v or "").strip().lower()
        return v if v in ("agree", "disagree", "uncertain") else "uncertain"

    @field_validator("issues", mode="before")
    @classmethod
    def _issues(cls, v: Any) -> list[str]:
        if v is None:
            return []
        if isinstance(v, str):
            return [v] if v.strip() else []
        return [str(x) for x in v if str(x).strip()]


# ------------------------------------------------------------------------------- passages
def _split_long(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    out, buf = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", text):
        while len(sent) > limit:  # no sentence boundary: hard split
            if buf:
                out.append(buf)
                buf = ""
            out.append(sent[:limit])
            sent = sent[limit:]
        if buf and len(buf) + len(sent) + 1 > limit:
            out.append(buf)
            buf = ""
        buf = f"{buf} {sent}".strip()
    if buf:
        out.append(buf)
    return out


def _paragraphs(text: str) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(paras) <= 1:  # PDF text often has no blank lines: group lines into ~600-char paragraphs
        paras, buf = [], ""
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            if HEADING_RE.match(line) and buf:
                paras.append(buf)
                buf = ""
            buf = f"{buf}\n{line}".strip()
            if len(buf) >= 600 and line.endswith((".", "?", "!", ":")):
                paras.append(buf)
                buf = ""
        if buf:
            paras.append(buf)
    return paras


def plan_passages(pages: list[ExtractedPage] | list[tuple[int, str]], char_budget: int) -> list[dict[str, Any]]:
    """Split pages into passages of at most ``char_budget`` characters with page/paragraph references.
    A chapter/unit heading always starts a new passage, so unrelated chapters are never merged."""
    items = [(p.page_number, p.text) if isinstance(p, ExtractedPage) else p for p in pages]
    chunks: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    chapter: str | None = None

    def flush() -> None:
        nonlocal cur
        if cur and cur["text"].strip():
            refs = cur["refs"]
            a, b = refs[0], refs[-1]
            cur["passage_ref"] = f"p.{a[0]} ¶{a[1]}" + ("" if a == b else f" – p.{b[0]} ¶{b[1]}")
            cur["pages"] = sorted({r[0] for r in refs})
            del cur["refs"]
            chunks.append(cur)
        cur = None

    for pno, text in items:
        if not (text or "").strip():
            continue
        for pi, para in enumerate(_paragraphs(text), 1):
            m = HEADING_RE.match(para.splitlines()[0])
            if m:
                flush()
                chapter = m.group(1).strip()[:200]
            for piece in _split_long(para, char_budget):
                if cur and len(cur["text"]) + len(piece) + 2 > char_budget:
                    flush()
                if cur is None:
                    cur = {"text": "", "refs": [], "chapter": chapter}
                cur["text"] = f"{cur['text']}\n\n{piece}".strip()
                cur["refs"].append((pno, pi))
    flush()
    return chunks


def text_quality(text: str) -> dict[str, Any]:
    n = len(text)
    if not n:
        return {"chars": 0, "alpha_ratio": 0.0, "quality": "empty"}
    alpha = sum(ch.isalpha() or ch.isspace() for ch in text) / n
    words = text.split()
    long_garbage = sum(1 for w in words if len(w) > 25) / max(1, len(words))
    q = "good" if alpha >= 0.8 and long_garbage < 0.02 and n >= 300 else "check" if alpha >= 0.6 else "poor"
    return {"chars": n, "alpha_ratio": round(alpha, 3), "long_token_ratio": round(long_garbage, 3), "quality": q}


def _char_budget(s: GenerationSettings, model_ctx: int | None) -> int:
    n_ctx = min(s.n_ctx, model_ctx) if model_ctx else s.n_ctx
    tokens_for_passage = n_ctx - min(s.max_tokens, n_ctx // 2) - 700  # 700 ~ instructions + JSON template
    return max(600, min(s.passage_chars, int(tokens_for_passage * 3.0)))  # ~3 chars/token, conservative


# ------------------------------------------------------------------------------- model resolution
def _resolve_model(session: Session, s: GenerationSettings) -> dict[str, Any]:
    if s.model_id:
        m = session.get(LLMModel, s.model_id)
        if not m:
            raise BatchError("Selected model not found")
        if m.runtime not in ("llamacpp_server", "ollama", "mock"):
            raise BatchError("Dataset generation uses local models only (llama.cpp, Ollama or the dry-run mock)")
        if m.runtime == "llamacpp_server" and m.verification_status not in ("test_prompt_ok", "load_ok", "metadata_ok"):
            raise BatchError(f"Model status is '{m.verification_status}'. Verify it in Model Laboratory first.")
        mf = ms.model_file(m)
        return {"kind": "model", "id": m.id, "label": f"{m.name} [{m.runtime}]", "name": m.name, "runtime": m.runtime,
                "quantization": m.quantization, "licence": m.licence, "repo_id": m.repo_id,
                "sha256": mf.sha256 if mf else None, "context_length": m.context_length,
                "verification_status": m.verification_status, "is_dry_run": m.runtime == "mock"}
    if s.provider_config_id:
        cfg = session.get(ProviderConfig, s.provider_config_id)
        if not cfg:
            raise BatchError("Provider configuration not found")
        label = f"Claude {cfg.model_name}" if cfg.kind == "anthropic" else f"{cfg.kind}:{cfg.model_name or cfg.name}"
        return {"kind": "provider", "id": cfg.id, "label": label, "name": cfg.name, "runtime": cfg.kind,
                "model_name": cfg.model_name, "is_external": cfg.is_external, "context_length": None,
                "effort": (cfg.extra or {}).get("effort"), "is_dry_run": cfg.kind == "mock"}
    raise BatchError("Select a model for generation")


def _provider(session: Session, b: GenerationBatch, s: GenerationSettings, params: GenerationDefaults,
              doc_ids: list[str | None]) -> ChatProvider:
    if b.model_id:
        if b.model_id in PROVIDER_OVERRIDES:
            return PROVIDER_OVERRIDES[b.model_id]
        m = session.get(LLMModel, b.model_id)
        if not m:
            raise BatchError("Model no longer exists")
        prov, _ = ms.provider_for_model(session, m, params, allow_foreign_runtime=s.allow_foreign_runtime)
        return prov
    cfg = session.get(ProviderConfig, b.provider_config_id)
    if not cfg:
        raise BatchError("Provider configuration no longer exists")
    flags = []
    override = PROVIDER_OVERRIDES.get(cfg.id)
    for d in doc_ids:
        doc = session.get(Document, d) if d else None
        flags.append(doc.provenance.external_processing_permitted if doc and doc.provenance else None)
    registry.ensure_external_allowed(cfg, flags)  # checked even for test overrides
    return override or registry.build_provider(cfg)


def _metrics(res: GenerationResult) -> dict[str, Any]:
    return {"latency_ms": res.latency_ms, "ttft_ms": res.ttft_ms, "prompt_tokens": res.prompt_tokens,
            "completion_tokens": res.completion_tokens, "tokens_per_s": res.tokens_per_s,
            "token_count_method": res.token_count_method, "peak_rss_mb": res.peak_rss_mb, "finish_reason": res.finish_reason,
            **({"cost_usd": res.raw["cost_usd"]} if (res.raw or {}).get("cost_usd") is not None else {})}


# ------------------------------------------------------------------------------- batch creation
def _new_batch(session: Session, kind: str, s: GenerationSettings, doc_id: str | None, prompt_version: str,
               extra_config: dict[str, Any]) -> GenerationBatch:
    snap = _resolve_model(session, s)
    params, notes = s.runtime_params(snap.get("context_length"))
    cfg = {**extra_config, "settings": s.model_dump(), "runtime_params": params.model_dump(), "adjustments": notes,
           "prompt_version": prompt_version, "model": snap}
    b = GenerationBatch(kind=kind, document_id=doc_id, model_id=s.model_id,
                        provider_config_id=None if s.model_id else s.provider_config_id, model_snapshot=snap, config=cfg,
                        prompt_version=prompt_version, status="pending")
    session.add(b)
    session.flush()
    return b


def create_textbook_batch(session: Session, req: dict[str, Any]) -> GenerationBatch:
    s = GenerationSettings.model_validate(req.get("settings") or {})
    doc = session.get(Document, req.get("document_id"))
    if not doc:
        raise BatchError("Document not found")
    perm = check_benchmark_use(doc.provenance, "adaptation")
    if not perm["allowed"]:
        audit(session, "generation.blocked", "document", doc.id, reason=perm["reason"], use="adaptation")
        raise PermissionError(perm["reason"])
    cls = current_classification(doc)
    if cls and cls.doc_type in ("exam_paper", "marking_scheme"):
        raise BatchError("Use the examination-paper workflow for exam papers; textbook generation writes new questions from teaching material")
    pages = _selected_pages(session, doc.id, req)
    snap_ctx = _resolve_model(session, s).get("context_length")
    budget = _char_budget(s, snap_ctx)
    passages = plan_passages(pages, budget)
    chap = (req.get("chapter") or "").strip().lower()
    if chap:
        passages = [p for p in passages if p["chapter"] and chap in p["chapter"].lower()]
    kw = (req.get("topic_keyword") or "").strip().lower()
    if kw:
        passages = [p for p in passages if kw in p["text"].lower()]
    passages = [p for p in passages if text_quality(p["text"])["quality"] != "poor" or req.get("include_poor_text")]
    if not passages:
        raise BatchError("No usable passages in the selected pages/chapter/topic")
    extra = {
        "workflow": "textbook", "document_id": doc.id, "document": doc.filename, "permission": perm,
        "subject": req.get("subject") or (cls.subject if cls else None) or "unknown",
        "form": req.get("form") or (cls.level if cls else None) or "unknown",
        "topic": req.get("topic") or None, "chapter": req.get("chapter") or None,
        "topic_keyword": req.get("topic_keyword") or None, "page_from": req.get("page_from"), "page_to": req.get("page_to"),
        "language": req.get("language") or "English", "char_budget": budget, "passages": len(passages),
    }
    b = _new_batch(session, "textbook", s, doc.id, prompts.TEXTBOOK_PROMPT_VERSION, extra)
    for i, p in enumerate(passages):
        b.chunks.append(GenerationChunk(idx=i, pages=p["pages"], passage_ref=p["passage_ref"], chapter=p["chapter"], text=p["text"]))
    session.flush()
    audit(session, "generation.batch_created", "generation_batch", b.id, kind="textbook", passages=len(passages), model=b.model_snapshot.get("label"))
    return b


def _selected_pages(session: Session, doc_id: str, req: dict[str, Any]) -> list[ExtractedPage]:
    q = select(ExtractedPage).where(ExtractedPage.document_id == doc_id).order_by(ExtractedPage.page_number)
    if req.get("page_from"):
        q = q.where(ExtractedPage.page_number >= int(req["page_from"]))
    if req.get("page_to"):
        q = q.where(ExtractedPage.page_number <= int(req["page_to"]))
    return list(session.scalars(q))


def preview_textbook(session: Session, req: dict[str, Any]) -> dict[str, Any]:
    """Extraction preview + quality review before any model is run."""
    s = GenerationSettings.model_validate(req.get("settings") or {})
    doc = session.get(Document, req.get("document_id"))
    if not doc:
        raise BatchError("Document not found")
    perm = check_benchmark_use(doc.provenance, "adaptation")
    model_ctx = None
    if s.model_id:
        m = session.get(LLMModel, s.model_id)
        model_ctx = m.context_length if m else None
    budget = _char_budget(s, model_ctx)
    pages = _selected_pages(session, doc.id, req)
    passages = plan_passages(pages, budget)
    chap = (req.get("chapter") or "").strip().lower()
    chapters = sorted({p["chapter"] for p in passages if p["chapter"]})
    if chap:
        passages = [p for p in passages if p["chapter"] and chap in p["chapter"].lower()]
    kw = (req.get("topic_keyword") or "").strip().lower()
    if kw:
        passages = [p for p in passages if kw in p["text"].lower()]
    page_q = [{"page_number": p.page_number, "method": p.method, "ocr_confidence": p.ocr_confidence,
               "image_count": p.image_count, **text_quality(p.text)} for p in pages]
    return {
        "document": {"id": doc.id, "filename": doc.filename, "page_count": doc.page_count, "text_kind": doc.text_kind},
        "permission": perm, "char_budget": budget, "chapters": chapters,
        "passages": [{"idx": i, "pages": p["pages"], "passage_ref": p["passage_ref"], "chapter": p["chapter"],
                      "chars": len(p["text"]), "preview": p["text"][:600], **{k: v for k, v in text_quality(p["text"]).items() if k != "chars"}}
                     for i, p in enumerate(passages[:200])],
        "passage_count": len(passages), "pages": page_q[:400],
        "estimated_questions": len(passages) * s.questions_per_passage,
        "note": "Each passage is sent to the model separately with its page/paragraph reference.",
    }


def create_answer_batch(session: Session, req: dict[str, Any]) -> GenerationBatch:
    """Proposed answers + marking guides for existing questions (normally SOURCE_EXAM_QUESTION records)."""
    s = GenerationSettings.model_validate(req.get("settings") or {})
    qids: list[str] = list(req.get("question_ids") or [])
    doc_id = req.get("document_id")
    if not qids and doc_id:
        qids = [q.id for q in session.scalars(select(Question).where(
            Question.source_document_id == doc_id, Question.status.notin_(["REJECTED", "RETIRED"])).order_by(Question.created_at))]
    if not qids:
        raise BatchError("No questions selected")
    extra = {"workflow": "exam_answers", "question_count": len(qids), "document_id": doc_id}
    b = _new_batch(session, "exam_answers", s, doc_id, prompts.EXAM_ANSWER_PROMPT_VERSION, extra)
    for i, qid in enumerate(qids):
        q = session.get(Question, qid)
        if not q:
            continue
        c = GenerationChunk(idx=i, question_id=qid, pages=q.source_pages or [],
                            passage_ref=f"Q{q.question_number or '?'}" + (f" p.{','.join(map(str, q.source_pages))}" if q.source_pages else ""))
        blocked = answer_gate(session, q)
        if blocked:
            c.status, c.error = "blocked", blocked
        b.chunks.append(c)
    session.flush()
    audit(session, "generation.batch_created", "generation_batch", b.id, kind="exam_answers", questions=len(qids))
    return b


def create_verification_batch(session: Session, req: dict[str, Any]) -> GenerationBatch:
    s = GenerationSettings.model_validate(req.get("settings") or {})
    qids = list(req.get("question_ids") or [])
    if not qids:
        raise BatchError("No questions selected")
    b = _new_batch(session, "verification", s, None, prompts.VERIFY_PROMPT_VERSION, {"workflow": "verification"})
    for i, qid in enumerate(qids):
        q = session.get(Question, qid)
        if not q:
            continue
        c = GenerationChunk(idx=i, question_id=qid, pages=q.source_pages or [], passage_ref=f"Q{q.question_number or i + 1}")
        if not latest_answer(session, qid):
            c.status, c.error = "blocked", "No proposed answer to verify"
        b.chunks.append(c)
    session.flush()
    return b


def answer_gate(session: Session, q: Question) -> str | None:
    """Reasons a proposed answer must NOT be generated now (never silently answer an incomplete question).
    Flags added here are reflected in the question's validation straight away."""
    before = list(q.flags or [])
    reason = _answer_gate(session, q)
    if list(q.flags or []) != before:
        session.flush()
        q.validation = validate_question(session, q, list(session.scalars(select(Question).where(Question.subject == q.subject))))
    return reason


def _answer_gate(session: Session, q: Question) -> str | None:
    if q.source_document_id:
        doc = session.get(Document, q.source_document_id)
        use = "extraction" if q.origin == "exam_extracted" else "adaptation"
        perm = check_benchmark_use(doc.provenance if doc else None, use)
        if not perm["allowed"]:
            return f"Permission: {perm['reason']}"
    flags = set(q.flags or [])
    if (q.has_diagram or "references_figure_or_table" in flags) and "VISUAL_TRANSCRIBED" not in flags:
        q.flags = list(dict.fromkeys((q.flags or []) + ["NEEDS_SOURCE_VISUAL_REVIEW"]))
        return "NEEDS_SOURCE_VISUAL_REVIEW: the question depends on a diagram/table that is not available"
    text = (q.question_text or "").strip()
    if len(text) < 15 or text.endswith((":", "...", "…")) and not q.options:
        q.flags = list(dict.fromkeys((q.flags or []) + ["QUESTION_INCOMPLETE"]))
        return "QUESTION_INCOMPLETE: the question text looks incomplete; fix the extraction first"
    return None


# ------------------------------------------------------------------------------- run control
def start_batch(session: Session, batch_id: str, retry_failed: bool = False) -> str:
    b = session.get(GenerationBatch, batch_id)
    if not b:
        raise BatchError("Batch not found")
    if b.status == "cancelled":
        raise BatchError("This batch was cancelled; create a new batch")
    if b.job_id:
        j = session.get(Job, b.job_id)
        if j and j.status in ("queued", "running"):
            raise BatchError("This batch is already running")
    if not retry_failed and not any(c.status in ("pending", "running") for c in b.chunks):
        raise BatchError("Nothing left to run" + (" (use 'retry failed')" if any(c.status == "failed" for c in b.chunks) else ""))
    jid = submit("dataset.batch_run", {"batch_id": batch_id, "retry_failed": retry_failed}, resumable=True,
                 resource_key="inference", message=f"{b.kind} generation", session=session)
    b.job_id = jid
    b.status = "queued"
    audit(session, "generation.batch_started", "generation_batch", batch_id, job_id=jid, retry_failed=retry_failed)
    return jid


def pause_batch(session: Session, batch_id: str) -> None:
    b = session.get(GenerationBatch, batch_id)
    if not b or not b.job_id:
        raise BatchError("Batch is not running")
    b.config = {**b.config, "stop_reason": "pause"}
    session.flush()
    session.commit()
    request_cancel(b.job_id)
    with session_scope() as s2:
        j = s2.get(Job, b.job_id)
        if j and j.status == "cancelled":  # was still queued
            bb = s2.get(GenerationBatch, batch_id)
            bb.status = "paused"


def cancel_batch(session: Session, batch_id: str) -> None:
    b = session.get(GenerationBatch, batch_id)
    if not b:
        raise BatchError("Batch not found")
    b.config = {**b.config, "stop_reason": "cancel"}
    b.status = "cancelled"
    if b.job_id:
        session.commit()
        request_cancel(b.job_id)
    audit(session, "generation.batch_cancelled", "generation_batch", batch_id)


def _counts(b: GenerationBatch) -> dict[str, Any]:
    st: dict[str, int] = {}
    for c in b.chunks:
        st[c.status] = st.get(c.status, 0) + 1
    created = sum(len(c.created_question_ids or []) for c in b.chunks)
    cost = _batch_cost(b)
    return {"chunks": len(b.chunks), **st, "questions_created": created, **({"cost_usd": cost} if cost else {})}


def cost_estimate(snapshot: dict[str, Any], kind: str, chunk_chars: list[int], settings: "GenerationSettings") -> dict[str, Any] | None:
    """Rough USD range for a batch on a paid API model, before anything is sent. Thinking tokens make
    output length vary, so a low-high range is given; the actual cost is recorded per item from usage."""
    if snapshot.get("runtime") != "anthropic":
        return None
    from ..providers.anthropic_api import estimate_cost

    model = snapshot.get("model_name") or "claude-opus-5-5"
    inp = sum(1300 + n / 3.5 for n in chunk_chars)
    per_out = (900 + 700 * settings.questions_per_passage) if kind == "textbook" else 1600
    out = per_out * len(chunk_chars)
    lo, hi = estimate_cost(model, int(inp), int(out * 0.6)), estimate_cost(model, int(inp), int(out * 1.8))
    if lo is None:
        return None
    return {"model": model, "items": len(chunk_chars), "input_tokens_est": int(inp), "output_tokens_est": int(out),
            "usd_low": round(lo, 2), "usd_high": round(hi, 2),
            "note": "Estimate only (list prices, effort setting changes thinking length). Actual cost is recorded per item."}


def batch_estimate(session: Session, b: GenerationBatch) -> dict[str, Any] | None:
    s = GenerationSettings.model_validate(b.config["settings"])
    chars = []
    for c in b.chunks:
        if c.status != "pending":
            continue
        if c.text:
            chars.append(len(c.text))
        else:
            q = session.get(Question, c.question_id) if c.question_id else None
            chars.append(len((q.question_text or "") + (q.stem_context or "")) if q else 400)
    return cost_estimate(b.model_snapshot or {}, b.kind, chars, s)


def _batch_cost(b: GenerationBatch) -> float:
    return round(sum(float((c.metrics or {}).get("cost_usd") or 0) for c in b.chunks), 4)


@handler("dataset.batch_run")
def _job_batch_run(ctx: JobContext) -> dict[str, Any]:
    bid = ctx.params["batch_id"]
    with session_scope() as s:
        b = s.get(GenerationBatch, bid)
        if not b:
            raise BatchError("Batch not found")
        if b.status == "cancelled":
            return {"message": "Batch was cancelled"}
        b.status, b.job_id, b.error = "running", ctx.job_id, None
        b.config = {k: v for k, v in b.config.items() if k != "stop_reason"}
        for c in b.chunks:
            if c.status == "running":  # interrupted run
                c.status = "pending"
            if ctx.params.get("retry_failed") and c.status == "failed":
                c.status, c.error = "pending", None
        todo = [c.id for c in b.chunks if c.status == "pending"]
        settings = GenerationSettings.model_validate(b.config["settings"])
        params = GenerationDefaults.model_validate(b.config["runtime_params"])
        kind = b.kind
        doc_ids = [b.document_id] if b.document_id else list({s.get(Question, c.question_id).source_document_id
                                                              for c in b.chunks if c.question_id and s.get(Question, c.question_id)})
        try:
            provider = _provider(s, b, settings, params, doc_ids)
        except ResourceBlocked as e:
            b.status, b.error = "blocked_resources", str(e)
            raise RuntimeError(f"Not started - resource safeguard: {e}") from e
        label = b.model_snapshot.get("label")
        spent = _batch_cost(b)
    cap = settings.max_cost_usd
    cap_hit = False
    cancel = threading.Event()
    stop_watch = threading.Event()

    def watch() -> None:
        while not stop_watch.wait(1.0):
            try:
                if ctx.cancelled():
                    cancel.set()
                    return
            except Exception:  # noqa: BLE001
                pass

    w = threading.Thread(target=watch, daemon=True)
    w.start()
    limit = settings.batch_size
    done_now = 0
    try:
        for i, cid in enumerate(todo):
            if done_now >= limit:
                break
            if cap is not None and spent >= cap:
                cap_hit = True
                break
            if cancel.is_set():
                raise JobCancelled()
            ctx.check_cancelled()
            with session_scope() as s:
                c = s.get(GenerationChunk, cid)
                c.status, c.attempts = "running", c.attempts + 1
                ref = c.passage_ref
            ctx.update(i, len(todo), f"{kind}: {i + 1}/{len(todo)} ({ref})", force=True)
            try:
                with session_scope() as s:
                    b = s.get(GenerationBatch, bid)
                    c = s.get(GenerationChunk, cid)
                    if kind == "textbook":
                        _run_textbook_chunk(s, b, c, provider, params, settings, label, cancel)
                    elif kind == "exam_answers":
                        _run_answer_chunk(s, b, c, provider, params, settings, label, cancel)
                    else:
                        _run_verify_chunk(s, b, c, provider, params, settings, label, cancel)
                    if c.status == "running":
                        c.status = "done"
                    spent += float((c.metrics or {}).get("cost_usd") or 0)
                done_now += 1
            except (ProviderCancelled, JobCancelled):
                with session_scope() as s:
                    s.get(GenerationChunk, cid).status = "pending"
                raise JobCancelled() from None
            except Exception as e:  # noqa: BLE001  one failing chunk never loses the others
                log.warning("chunk %s failed: %s", cid, e)
                raw = getattr(e, "raw", None)
                with session_scope() as s:
                    c = s.get(GenerationChunk, cid)
                    c.status, c.error = "failed", f"{type(e).__name__}: {e}"[:2000]
                    if raw:
                        c.raw_output = raw[:20000]
                    if getattr(e, "metrics", None):
                        c.metrics = e.metrics  # type: ignore[attr-defined]
                        spent += float((c.metrics or {}).get("cost_usd") or 0)
                    if getattr(e, "issues", None):
                        c.structural_issues = e.issues  # type: ignore[attr-defined]
                done_now += 1
                if isinstance(provider, LlamaCppProvider) and not provider.server.alive:
                    raise RuntimeError(f"llama-server stopped (exit code {provider.server.poll_exit()}); "
                                       "completed chunks are saved - resume the batch to continue") from e
    except JobCancelled:
        with session_scope() as s:
            b = s.get(GenerationBatch, bid)
            b.status = "cancelled" if b.config.get("stop_reason") == "cancel" else "paused"
            b.counts = _counts(b)
        raise
    except Exception as e:
        with session_scope() as s:
            b = s.get(GenerationBatch, bid)
            b.status, b.error, b.counts = "failed", str(e)[:2000], _counts(b)
        raise
    finally:
        stop_watch.set()
    with session_scope() as s:
        b = s.get(GenerationBatch, bid)
        b.counts = _counts(b)
        pending = b.counts.get("pending", 0)
        failed = b.counts.get("failed", 0)
        b.status = "paused" if pending else ("completed_with_failures" if failed else "completed")
        audit(s, "generation.batch_run", "generation_batch", bid, counts=b.counts, status=b.status)
        counts, status, model_id = dict(b.counts), b.status, b.model_id
    st_loaded = loaded_models.status()
    if settings.release_model_after_batch and not pending and st_loaded and st_loaded["model_id"] == model_id:
        loaded_models.unload()  # release model memory once the batch is finished
    msg = {"paused": (f"Paused: spending cap ${cap:.2f} reached (spent ${spent:.2f}); raise the cap and resume to continue"
                      if cap_hit else f"Paused after {done_now} item(s) (batch size {limit}); resume to continue"),
           "completed": "Completed", "completed_with_failures": f"Completed; {failed} item(s) failed (retry failed only)"}[status]
    out = {"batch_id": bid, "status": status, **counts, "message": f"{msg}. {counts.get('questions_created', 0)} question(s) created."}
    if kind == "exam_answers":
        out.update({"drafted": counts.get("done", 0), "failed": failed, "blocked": counts.get("blocked", 0)})
    return out


# ------------------------------------------------------------------------------- chunk workers
class _OutputError(ChunkFailed):
    """Model output unusable. Carries raw text, metrics and issues so they survive the rollback of the
    failed chunk's transaction and are stored on the failed chunk for inspection."""

    def __init__(self, msg: str, raw: str, metrics: dict[str, Any], issues: list[dict[str, Any]] | None = None) -> None:
        super().__init__(msg)
        self.raw, self.metrics, self.issues = raw, metrics, issues or []


def _call_json(provider: ChatProvider, system: str, user: str, params: GenerationDefaults, timeout: float,
               cancel: threading.Event) -> tuple[Any, GenerationResult, dict[str, Any]]:
    res = provider.chat([{"role": "system", "content": system}, {"role": "user", "content": user}], params, timeout,
                        cancel=cancel, json_mode=True)
    m = _metrics(res)
    try:
        data = registry.extract_json(res.text)
        m["json_valid"] = True
    except ValueError as e:
        m["json_valid"] = False
        raise _OutputError(f"malformed JSON output: {e}", res.text, m) from e
    if res.finish_reason == "length":
        m["truncated"] = True
    return data, res, m


def _weighted_plan(dist: dict[str, float], n: int, rng: random.Random) -> list[str]:
    keys = sorted(dist)
    return rng.choices(keys, weights=[dist[k] for k in keys], k=n)


def _run_textbook_chunk(s: Session, b: GenerationBatch, c: GenerationChunk, provider: ChatProvider, params: GenerationDefaults,
                        st: GenerationSettings, label: str, cancel: threading.Event) -> None:
    cfg = b.config
    n = st.questions_per_passage
    rng = random.Random(f"{st.seed}-{b.id}-{c.idx}")
    types = _weighted_plan(st.question_type_distribution, n, rng)
    diffs = _weighted_plan(st.difficulty_distribution, n, rng)
    plan = "; ".join(f"question {i + 1}: {t}, {d}" for i, (t, d) in enumerate(zip(types, diffs)))
    user = prompts.TEXTBOOK_USER.format(
        subject=cfg.get("subject"), form=cfg.get("form"), topic=cfg.get("topic") or c.chapter or "as covered by the passage",
        passage_ref=f"{cfg.get('document')} {c.passage_ref}", passage=c.text, n=n, types=", ".join(dict.fromkeys(types)),
        difficulty=plan, example_type=types[0])
    data, res, m = _call_json(provider, prompts.TEXTBOOK_SYSTEM, user, params, st.timeout_s, cancel)
    c.raw_output, c.metrics = res.text[:20000], m
    items = data.get("questions") if isinstance(data, dict) and "questions" in data else (
        data if isinstance(data, list) else [data] if isinstance(data, dict) and "question_text" in data else [])
    if not isinstance(items, list):
        items = []
    issues_all: list[dict[str, Any]] = []
    created: list[str] = []
    stats = {"items": len(items), "structural_rejects": 0, "duplicates": 0, "copied": 0, "accepted": 0}
    for k, item in enumerate(items[: n + 2]):
        if len(created) >= n:
            break
        if isinstance(item, dict) and str(item.get("difficulty") or "").lower() not in DIFFICULTIES and k < len(diffs):
            issues_all.append({"code": "difficulty_replaced", "severity": "warning", "item": k,
                               "message": f"model gave difficulty {item.get('difficulty')!r}; using the planned {diffs[k]!r}"})
            item = {**item, "difficulty": diffs[k]}
        iss = structural_issues(item, question_types=QUESTION_TYPES)
        issues_all += [{**i, "item": k} for i in iss]
        if any(i["severity"] == "error" for i in iss):
            stats["structural_rejects"] += 1
            continue
        try:
            g = GeneratedQuestion.model_validate(item)
        except ValidationError as e:
            stats["structural_rejects"] += 1
            issues_all.append({"code": "schema", "severity": "error", "message": str(e)[:300], "item": k})
            continue
        h = content_hash(g.question_text)
        if s.scalar(select(Question.id).where(Question.content_hash == h, Question.status.notin_(["REJECTED", "RETIRED"]))):
            stats["duplicates"] += 1
            issues_all.append({"code": "duplicate", "severity": "warning", "message": "identical question already exists; skipped", "item": k})
            continue
        if "spoon" in g.question_text.lower() and "spoon" not in c.text.lower():
            stats["copied"] += 1
            issues_all.append({"code": "copied_example", "severity": "error", "message": "copied the format example from the prompt; rejected", "item": k})
            continue
        ov = verbatim_overlap(g.question_text, c.text)
        if ov >= COPY_REJECT_OVERLAP:
            stats["copied"] += 1
            issues_all.append({"code": "copied_text", "severity": "error", "message": f"{ov:.0%} copied verbatim from the source; rejected", "item": k})
            continue
        if g.question_type == "multiple_choice" and (not g.options or len(g.options) < 3):
            g.question_type, g.options = "short_answer", None
        flags = ["generated_unreviewed"] + (["ANSWER_UNCERTAIN"] if g.uncertain else [])
        if m.get("truncated"):
            flags.append("output_truncated")
        q = Question(
            origin="textbook_generated", record_label=RECORD_LABELS["textbook_generated"],
            source_document_id=b.document_id, source_pages=c.pages, source_passage=c.text[:8000],
            question_text=g.question_text.strip(), question_type=g.question_type, options=g.options, marks=g.marks,
            marks_source="generated", subject=cfg.get("subject"), topic=g.topic or cfg.get("topic") or c.chapter,
            subtopic=(item.get("subtopic") or None) if isinstance(item.get("subtopic"), str) else None,
            level=cfg.get("form"), form=cfg.get("form"), difficulty=(g.difficulty or "medium").lower(),
            language=cfg.get("language") or "English",
            learning_objective=None, objective_verified=False,  # never invent a syllabus objective
            status="GENERATED", generated_by=f"{label} [{prompts.TEXTBOOK_PROMPT_VERSION}]", flags=flags,
            generation_model_id=b.model_id or b.provider_config_id, prompt_version=prompts.TEXTBOOK_PROMPT_VERSION,
            generation_config={**{k: v for k, v in cfg.items() if k != "permission"}, "chunk": {"idx": c.idx, "pages": c.pages, "passage_ref": c.passage_ref}},
            generation_batch_id=b.id, verification_status="unverified", content_hash=h,
        )
        s.add(q)
        s.flush()
        save_answer_and_rubric(s, q, g, "generated", q.generated_by)
        s.flush()
        q.validation = validate_question(s, q, list(s.scalars(select(Question).where(Question.subject == q.subject))))
        q.status = "PENDING_REVIEW"
        created.append(q.id)
    stats["accepted"] = len(created)
    c.structural_issues = issues_all
    c.metrics = {**m, **stats}
    c.created_question_ids = (c.created_question_ids or []) + created
    if not created:
        raise _OutputError(f"no valid questions in model output ({stats})", res.text, c.metrics, issues_all)


def _text_of(v: Any) -> Any:
    """Small models sometimes return a list where one string is expected. Join the text; invent nothing."""
    if isinstance(v, list):
        parts = [x if isinstance(x, str) else x.get("description") or x.get("text") if isinstance(x, dict) else None for x in v]
        parts = [p.strip() for p in parts if isinstance(p, str) and p.strip()]
        return "\n".join(parts) if parts else None
    return v


def _normalise_answer_shape(d: dict[str, Any]) -> dict[str, Any]:
    d = dict(d)
    for k in ("reference_answer", "final_answer", "working", "understanding"):
        if isinstance(d.get(k), list):
            d[k] = _text_of(d[k])
    for k in ("acceptable_alternatives", "common_misconceptions", "missing_information", "ambiguities", "assumptions"):
        v = d.get(k)
        if isinstance(v, str):
            d[k] = [v] if v.strip() else []
        elif isinstance(v, list):
            d[k] = [x if isinstance(x, str) else str(_text_of([x]) or "") for x in v if x]
    if not (isinstance(d.get("reference_answer"), str) and d["reference_answer"].strip()):
        fa = d.get("final_answer")
        d["reference_answer"] = fa.strip() if isinstance(fa, str) else ""
    return d


def _run_answer_chunk(s: Session, b: GenerationBatch, c: GenerationChunk, provider: ChatProvider, params: GenerationDefaults,
                      st: GenerationSettings, label: str, cancel: threading.Event) -> None:
    q = s.get(Question, c.question_id)
    if not q:
        c.status, c.error = "blocked", "Question no longer exists"
        return
    gate = answer_gate(s, q)
    if gate:
        c.status, c.error = "blocked", gate
        return
    doc = s.get(Document, q.source_document_id) if q.source_document_id else None
    cls = current_classification(doc) if doc else None
    marks_known = q.marks is not None and q.marks_source in ("printed", "manual", "generated", "inferred")
    opts = "\n".join(f"{k}) {v}" for k, v in (q.options or {}).items())
    user = prompts.EXAM_ANSWER_USER.format(
        subject=q.subject or "unknown", form=q.form or q.level or "unknown",
        paper=q.paper_number or (cls.paper_number if cls else None) or "unknown", year=q.exam_year or "unknown",
        number=q.question_number or "?", marks=f"{q.marks:g}" if marks_known else "NOT PRINTED",
        stem=f"Shared context:\n{q.stem_context}\n" if q.stem_context else "", question=q.question_text,
        options=f"Options:\n{opts}\n" if opts else "",
        marks_rule=(prompts.MARKS_RULE_PRINTED.format(marks=f"{q.marks:g}") if marks_known else prompts.MARKS_RULE_MISSING))
    data, res, m = _call_json(provider, prompts.EXAM_ANSWER_SYSTEM, user, params, st.timeout_s, cancel)
    c.raw_output, c.metrics = res.text[:20000], m
    if isinstance(data, list):
        data = data[0] if data and isinstance(data[0], dict) else {}
    if isinstance(data, dict):
        data = _normalise_answer_shape(data)
    iss = []
    if not isinstance(data, dict) or not (data.get("reference_answer") or data.get("final_answer") or data.get("correct_option")):
        iss.append({"code": "missing_field", "severity": "error", "message": "no answer in output"})
    if isinstance(data, dict) and data.get("rubric") is not None and not isinstance(data.get("rubric"), list):
        iss.append({"code": "invalid_rubric", "severity": "error", "message": "rubric is not a list"})
    iss += placeholder_issues(data) if isinstance(data, dict) else []
    c.structural_issues = iss
    if iss:
        raise _OutputError("structurally invalid answer output", res.text, m, iss)
    try:
        d = ExamAnswerDraft.model_validate(data)
    except ValidationError as e:
        raise _OutputError(f"answer output failed schema validation: {str(e)[:300]}", res.text, m) from e
    if not d.reference_answer.strip():
        d.reference_answer = (d.final_answer or "").strip()
    if d.final_answer and d.final_answer.strip() and d.final_answer.strip() not in d.reference_answer:
        d.reference_answer = f"{d.reference_answer}\nFinal answer: {d.final_answer.strip()}".strip()
    flags = [f for f in (q.flags or []) if f not in ("ANSWER_UNCERTAIN", "MARKS_NOT_PRINTED")]
    if not marks_known:
        d.rubric = [RubricItem(description=r.description, marks=0) for r in d.rubric]  # never invent marks
        flags.append("MARKS_NOT_PRINTED")
    uncertain = d.uncertain or (d.confidence is not None and d.confidence < 0.5) or bool(d.missing_information)
    if uncertain:
        flags.append("ANSWER_UNCERTAIN")
    if any(VISUAL_WORDS.search(x) for x in d.missing_information):
        flags.append("NEEDS_SOURCE_VISUAL_REVIEW")
    if m.get("truncated"):
        flags.append("output_truncated")
    q.flags = list(dict.fromkeys(flags))
    save_answer_and_rubric(s, q, d, "generated", f"{label} [{prompts.EXAM_ANSWER_PROMPT_VERSION}]")
    if not marks_known:  # keep the rubric unallocated: total 0 until a reviewer sets the printed marks
        rub = latest_rubric(s, q.id)
        if rub:
            rub.total_marks = 0
    q.generation_config = {**(q.generation_config or {}), "answer_generation": {
        "batch_id": b.id, "model": b.model_snapshot, "prompt_version": prompts.EXAM_ANSWER_PROMPT_VERSION,
        "settings": b.config.get("settings"), "understanding": d.understanding, "topic": d.topic,
        "ambiguities": d.ambiguities, "assumptions": d.assumptions, "missing_information": d.missing_information,
        "confidence": d.confidence, "model_uncertain": d.uncertain}}
    if not q.topic and d.topic:
        q.topic = d.topic[:200]
    q.verification_status = "unverified"  # a new answer invalidates earlier verification
    if q.status in ("DRAFT", "GENERATED", "APPROVED"):
        q.status = "PENDING_REVIEW"
    s.flush()
    q.validation = validate_question(s, q, list(s.scalars(select(Question).where(Question.subject == q.subject))))
    c.created_question_ids = []
    audit(s, "dataset.answer_generated", "question", q.id, batch=b.id, uncertain=uncertain)


def _run_verify_chunk(s: Session, b: GenerationBatch, c: GenerationChunk, provider: ChatProvider, params: GenerationDefaults,
                      st: GenerationSettings, label: str, cancel: threading.Event) -> None:
    q = s.get(Question, c.question_id)
    ans = latest_answer(s, c.question_id) if q else None
    if not q or not ans:
        c.status, c.error = "blocked", "No proposed answer to verify"
        return
    rub = latest_rubric(s, q.id)
    rubric_txt = "\n".join(f"- {r.get('description')} ({r.get('marks')} marks)" for r in (rub.criteria if rub else [])) or "(none)"
    opts = "\n".join(f"{k}) {v}" for k, v in (q.options or {}).items())
    answer = ans.answer_text + (f"\nWorking: {ans.working}" if ans.working else "") + (f"\nCorrect option: {ans.correct_option}" if ans.correct_option else "")
    user = prompts.VERIFY_USER.format(subject=q.subject or "unknown", marks=q.marks if q.marks is not None else "not printed",
                                      question=((q.stem_context + "\n") if q.stem_context else "") + q.question_text,
                                      options=f"Options:\n{opts}" if opts else "", answer=answer, rubric=rubric_txt)
    data, res, m = _call_json(provider, prompts.VERIFY_SYSTEM, user, params, st.timeout_s, cancel)
    c.raw_output, c.metrics = res.text[:20000], m
    try:
        v = VerifyDraft.model_validate(data if isinstance(data, dict) else {})
    except ValidationError as e:
        raise _OutputError(f"verification output invalid: {e}", res.text, m) from e
    gen_model_id = q.generation_model_id or ((q.generation_config or {}).get("answer_generation") or {}).get("model", {}).get("id")
    gen_sha = None
    if gen_model_id:
        gm = s.get(LLMModel, gen_model_id)
        gf = ms.model_file(gm) if gm else None
        gen_sha = gf.sha256 if gf else None
    independent = bool(gen_model_id) and gen_model_id != b.model_id and not (gen_sha and gen_sha == b.model_snapshot.get("sha256"))
    s.add(QuestionVerification(
        question_id=q.id, batch_id=b.id, reference_answer_id=ans.id, generator_model=ans.generated_by,
        generator_prompt_version=q.prompt_version or ((q.generation_config or {}).get("answer_generation") or {}).get("prompt_version"),
        verifier_model_id=b.model_id, verifier_model=label, verifier_prompt_version=prompts.VERIFY_PROMPT_VERSION,
        independent=independent, verdict=v.verdict, disagreements=v.issues if v.verdict != "agree" else v.issues,
        details={"verifier_answer": v.your_answer, "rubric_ok": v.rubric_ok, "metrics": m}))
    q.verification_status = {"agree": "verified_agree" if independent else "verified_agree_non_independent",
                             "disagree": "disagreement", "uncertain": "verifier_uncertain"}[v.verdict]
    audit(s, "dataset.verified", "question", q.id, verdict=v.verdict, independent=independent)


# ------------------------------------------------------------------------------- views
def batch_view(session: Session, b: GenerationBatch, with_chunks: bool = True) -> dict[str, Any]:
    j = session.get(Job, b.job_id) if b.job_id else None
    out = {"id": b.id, "kind": b.kind, "document_id": b.document_id, "model": b.model_snapshot, "status": b.status,
           "prompt_version": b.prompt_version, "config": b.config, "counts": _counts(b), "error": b.error,
           "job": {"id": j.id, "status": j.status, "message": j.message, "progress": j.progress, "total": j.total} if j else None,
           "created_at": b.created_at.isoformat() if b.created_at else None,
           "updated_at": b.updated_at.isoformat() if b.updated_at else None}
    if with_chunks:
        out["chunks"] = [{"id": c.id, "idx": c.idx, "pages": c.pages, "passage_ref": c.passage_ref, "chapter": c.chapter,
                          "question_id": c.question_id, "status": c.status, "attempts": c.attempts, "error": c.error,
                          "metrics": c.metrics, "structural_issues": c.structural_issues,
                          "created_question_ids": c.created_question_ids, "text_preview": (c.text or "")[:300]}
                         for c in b.chunks]
    return out


def generation_model_comparison(session: Session) -> list[dict[str, Any]]:
    """Dataset-generation quality per model. Separate from tutor evaluation (Results pages):
    a model that writes good questions is not automatically a good tutor."""
    from collections import defaultdict

    rows: dict[tuple[str, str], dict[str, Any]] = defaultdict(lambda: {
        "requests": 0, "failed_requests": 0, "json_valid": 0, "json_checked": 0, "latency": [], "tps": [], "rss": [],
        "items": 0, "accepted": 0, "structural_rejects": 0, "blocked": 0, "done": 0, "attempted": 0, "question_ids": set()})
    for b in session.scalars(select(GenerationBatch)):
        key = (b.model_snapshot.get("label") or "?", b.kind)
        r = rows[key]
        r["is_dry_run"] = bool(b.model_snapshot.get("is_dry_run"))
        r["model_id"] = b.model_id
        for c in b.chunks:
            if c.status == "blocked":
                r["blocked"] += 1
                continue
            if c.attempts == 0:
                continue
            r["attempted"] += 1
            r["requests"] += c.attempts
            m = c.metrics or {}
            if c.status == "failed":
                r["failed_requests"] += 1
            if c.status == "done":
                r["done"] += 1
            if "json_valid" in m:
                r["json_checked"] += 1
                r["json_valid"] += 1 if m["json_valid"] else 0
            for k, dst in (("latency_ms", "latency"), ("tokens_per_s", "tps"), ("peak_rss_mb", "rss")):
                if m.get(k):
                    r[dst].append(float(m[k]))
            r["items"] += m.get("items", 0)
            r["accepted"] += m.get("accepted", 0)
            r["structural_rejects"] += m.get("structural_rejects", 0)
            r["question_ids"].update(c.created_question_ids or [])
            if c.question_id and b.kind != "textbook":
                r["question_ids"].add(c.question_id)
    out = []
    for (label, kind), r in rows.items():
        qs = [session.get(Question, q) for q in r["question_ids"]]
        qs = [q for q in qs if q]
        human = {k: sum(1 for q in qs if q.status == k) for k in ("APPROVED", "REJECTED", "NEEDS_REVISION")}
        ver = [v for v in session.scalars(select(QuestionVerification).where(QuestionVerification.question_id.in_([q.id for q in qs])))] if qs else []
        mean = lambda xs: round(sum(xs) / len(xs), 1) if xs else None  # noqa: E731
        out.append({
            "model": label, "model_id": r.get("model_id"), "task": kind, "is_dry_run": r.get("is_dry_run", False),
            "attempted": r["attempted"], "requests": r["requests"], "failed_requests": r["failed_requests"],
            "task_completion_rate": round(r["done"] / r["attempted"], 3) if r["attempted"] else None,
            "json_validity_rate": round(r["json_valid"] / r["json_checked"], 3) if r["json_checked"] else None,
            "structural_validity_rate": round(r["accepted"] / r["items"], 3) if r["items"] else None,
            "validation_clean_rate": round(sum(1 for q in qs if not (q.validation or {}).get("errors")) / len(qs), 3) if qs else None,
            "human_reviewed": sum(human.values()), "human_approved": human["APPROVED"], "human_rejected": human["REJECTED"],
            "human_needs_revision": human["NEEDS_REVISION"],
            "approval_rate": round(human["APPROVED"] / sum(human.values()), 3) if sum(human.values()) else None,
            "verifications": len(ver), "verifier_agreement_rate": round(sum(1 for v in ver if v.verdict == "agree") / len(ver), 3) if ver else None,
            "mean_latency_ms": mean(r["latency"]), "mean_tokens_per_s": mean(r["tps"]),
            "peak_rss_mb": round(max(r["rss"])) if r["rss"] else None, "questions": len(qs), "blocked_items": r["blocked"],
        })
    return sorted(out, key=lambda x: (x["task"], x["model"]))
