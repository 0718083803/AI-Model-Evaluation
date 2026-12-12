from __future__ import annotations

import os
import string
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import __version__
from ..config import AppSettings, data_dir, get_settings, update_settings
from ..db import backup_database, current_schema_version, get_session
from ..devices.adb import adb_path
from ..documents.extract import ocr_available
from ..documents.service import validate_root
from ..jobs import request_cancel
from ..modellab.compat import hardware_info
from ..orm import (
    AuditRecord, BenchmarkSuite, BenchmarkVersion, Document, Experiment, Job, LLMModel, ProviderConfig, Question,
)
from ..providers.llamacpp import loaded_models
from ..providers.registry import build_provider
from ..secrets import backend_name, delete_secret, has_secret, set_secret
from .common import bad, not_found, row

router = APIRouter(prefix="/api")


@router.get("/health")
def health(s: Session = Depends(get_session)) -> dict[str, Any]:
    from sqlalchemy import text

    s.execute(text("SELECT 1"))
    return {"ok": True, "version": __version__, "schema_version": current_schema_version()}


@router.get("/system/status")
def status(s: Session = Depends(get_session)) -> dict[str, Any]:
    st = get_settings()
    cnt = lambda q: s.scalar(q) or 0  # noqa: E731
    ocr_ok, ocr_msg = ocr_available()
    recent = list(s.scalars(select(Experiment).order_by(Experiment.created_at.desc()).limit(5)))
    llama_ok = bool(st.llama_server_path and Path(st.llama_server_path).is_file())
    return {
        "version": __version__, "schema_version": current_schema_version(), "data_dir": str(data_dir()),
        "hardware": hardware_info(str(st.resolved_models_dir())),
        "counts": {
            "models_registered": cnt(select(func.count(LLMModel.id))),
            "models_installed": cnt(select(func.count(LLMModel.id)).where(LLMModel.file_format == "gguf", LLMModel.verification_status != "retired")),
            "models_verified": cnt(select(func.count(LLMModel.id)).where(LLMModel.verification_status == "test_prompt_ok")),
            "documents": cnt(select(func.count(Document.id))),
            "documents_pending_review": cnt(select(func.count(Document.id)).where(Document.review_status == "pending")),
            "benchmark_suites": cnt(select(func.count(BenchmarkSuite.id))),
            "benchmark_versions_published": cnt(select(func.count(BenchmarkVersion.id)).where(BenchmarkVersion.status == "published")),
            "questions_total": cnt(select(func.count(Question.id))),
            "questions_approved": cnt(select(func.count(Question.id)).where(Question.status == "APPROVED")),
            "questions_pending_review": cnt(select(func.count(Question.id)).where(Question.status.in_(["PENDING_REVIEW", "GENERATED", "NEEDS_REVISION"]))),
            "experiments_completed": cnt(select(func.count(Experiment.id)).where(Experiment.status.in_(["completed", "completed_with_failures"]))),
            "experiments_running": cnt(select(func.count(Experiment.id)).where(Experiment.status.in_(["running", "queued"]))),
            "jobs_active": cnt(select(func.count(Job.id)).where(Job.status.in_(["queued", "running"]))),
        },
        "recent_experiments": [{"id": e.id, "name": e.name, "status": e.status,
                                "kind": "dataset" if e.dataset_version_id else "benchmark",
                                "created_at": e.created_at.isoformat()} for e in recent],
        "capabilities": {
            "ocr": {"available": ocr_ok, "detail": ocr_msg},
            "llama_server": {"available": llama_ok, "detail": st.llama_server_path or "not configured"},
            "adb": {"available": bool(adb_path()), "detail": adb_path() or "not found"},
            "external_ai_enabled": st.external_ai_enabled,
            "judge_configured": bool(st.judge_provider_id),
            "secret_store": backend_name(),
        },
        "loaded_model": loaded_models.status(),
    }


@router.get("/settings")
def get_settings_api() -> dict[str, Any]:
    return get_settings().model_dump()


@router.put("/settings")
def put_settings(patch: dict[str, Any]) -> dict[str, Any]:
    if "host" in patch and patch["host"] not in ("127.0.0.1", "localhost") and not patch.get("allow_lan", get_settings().allow_lan):
        raise bad("Binding to a non-loopback address requires allow_lan=true")
    if patch.get("local_permission_policy") not in (None, "flag", "strict"):
        raise bad("local_permission_policy must be 'flag' or 'strict'")
    for k in ("llama_server_path", "adb_path", "tesseract_path"):
        if patch.get(k) and not Path(patch[k]).is_file():
            raise bad(f"{k}: file not found: {patch[k]}")
    if "document_roots" in patch:
        if not isinstance(patch["document_roots"], list):
            raise bad("document_roots must be a list of absolute folder paths")
        cleaned = []
        for r in patch["document_roots"]:
            try:
                cleaned.append(str(validate_root(r)))
            except (ValueError, TypeError) as e:
                raise bad(f"document_roots: {e}") from e
        patch = {**patch, "document_roots": cleaned}
    try:
        return update_settings(patch).model_dump()
    except Exception as e:
        raise bad(str(e)) from e


class SecretIn(BaseModel):
    value: str


@router.get("/secrets/{ref}")
def secret_status(ref: str) -> dict[str, Any]:
    return {"ref": ref, "configured": has_secret(ref), "store": backend_name()}


@router.put("/secrets/{ref}")
def put_secret(ref: str, body: SecretIn) -> dict[str, Any]:
    if not body.value.strip():
        raise bad("Empty secret")
    where = set_secret(ref, body.value.strip())
    return {"ref": ref, "configured": True, "stored_in": where}


@router.delete("/secrets/{ref}")
def del_secret(ref: str) -> dict[str, Any]:
    delete_secret(ref)
    return {"ref": ref, "configured": has_secret(ref)}


@router.post("/system/backup")
def backup() -> dict[str, Any]:
    return {"path": str(backup_database())}


@router.get("/fs/list")
def fs_list(path: str = Query("")) -> dict[str, Any]:
    """Folder browser for the 'select folder' dialog (directories only; local app only)."""
    if not path:
        if os.name == "nt":
            drives = [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
            return {"path": "", "parent": None, "dirs": drives, "home": str(Path.home())}
        path = str(Path.home())
    p = Path(path).expanduser()
    if not p.is_absolute() or not p.is_dir():
        raise bad("Not a folder")
    dirs = []
    try:
        for e in sorted(os.scandir(p), key=lambda e: e.name.lower()):
            if e.is_dir(follow_symlinks=False) and not e.name.startswith((".", "$")):
                dirs.append(e.name)
    except PermissionError:
        pass
    parent = str(p.parent) if p.parent != p else ("" if os.name == "nt" else None)
    return {"path": str(p), "parent": parent, "dirs": dirs[:500], "home": str(Path.home())}


# --------------------------------------------------------------------------- jobs
@router.get("/jobs")
def jobs(limit: int = 50, s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return [row(j) for j in s.scalars(select(Job).order_by(Job.created_at.desc()).limit(limit))]


@router.get("/jobs/{job_id}")
def job(job_id: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    j = s.get(Job, job_id)
    if not j:
        raise not_found("Job")
    return row(j)


@router.post("/jobs/{job_id}/cancel")
def cancel(job_id: str) -> dict[str, Any]:
    return {"cancel_requested": request_cancel(job_id)}


@router.get("/audit")
def audit_log(limit: int = 100, s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return [row(a) for a in s.scalars(select(AuditRecord).order_by(AuditRecord.created_at.desc()).limit(limit))]


# --------------------------------------------------------------------------- AI providers
class ProviderIn(BaseModel):
    name: str
    kind: str
    base_url: str | None = None
    model_name: str | None = None
    api_key_ref: str | None = None
    api_key: str | None = None  # write-only; stored in the secret store, never in the DB
    is_external: bool = True
    timeout_s: float = 120
    max_tokens: int = 2048
    temperature: float = 0.0
    max_retries: int = 2
    extra: dict[str, Any] = {}


def _provider_out(p: ProviderConfig) -> dict[str, Any]:
    d = row(p)
    d["api_key_configured"] = has_secret(p.api_key_ref)
    return d


@router.get("/providers")
def providers(s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return [_provider_out(p) for p in s.scalars(select(ProviderConfig).order_by(ProviderConfig.created_at))]


def _apply_provider(p: ProviderConfig, body: ProviderIn) -> None:
    if body.kind not in ("openai_compat", "anthropic", "ollama", "mock"):
        raise bad("kind must be openai_compat, anthropic, ollama or mock")
    if body.kind == "anthropic":
        body.base_url = None
        body.model_name = body.model_name or "claude-opus-5-5"
        if str(body.extra.get("effort") or "medium") not in ("low", "medium", "high", "xhigh", "max"):
            raise bad("effort must be low, medium, high, xhigh or max")
    if body.kind == "openai_compat" and not (body.base_url and body.model_name):
        raise bad("OpenAI-compatible providers need base_url and model_name")
    if body.base_url and not body.base_url.startswith(("http://", "https://")):
        raise bad("base_url must be http(s)")
    for k in ("name", "kind", "base_url", "model_name", "timeout_s", "max_tokens", "temperature", "max_retries", "extra"):
        setattr(p, k, getattr(body, k))
    # Whether data leaves this computer is derived from the endpoint, not trusted from the client.
    from urllib.parse import urlparse

    host = (urlparse(body.base_url).hostname or "") if body.base_url else ""
    if body.kind == "mock":
        p.is_external = False
    elif body.kind == "anthropic":
        p.is_external = True  # always sends data to Anthropic
    elif body.base_url:
        p.is_external = host not in ("127.0.0.1", "localhost", "::1")
    else:
        p.is_external = body.kind == "openai_compat"  # ollama without URL uses the local daemon
    if body.api_key:
        p.api_key_ref = p.api_key_ref or body.api_key_ref or f"provider_{p.id}"
        try:
            set_secret(p.api_key_ref, body.api_key.strip())
        except Exception as e:  # never echo the key
            raise bad(f"Could not store the API key in the Windows secret store ({type(e).__name__}). "
                      "Alternatively set it as an environment variable before starting the app.") from None
    elif body.api_key_ref:
        p.api_key_ref = body.api_key_ref


@router.post("/providers")
def create_provider(body: ProviderIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    p = ProviderConfig(name=body.name, kind=body.kind)
    s.add(p)
    s.flush()
    _apply_provider(p, body)
    return _provider_out(p)


@router.put("/providers/{pid}")
def update_provider(pid: str, body: ProviderIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    p = s.get(ProviderConfig, pid)
    if not p:
        raise not_found("Provider")
    _apply_provider(p, body)
    return _provider_out(p)


@router.delete("/providers/{pid}")
def delete_provider(pid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    p = s.get(ProviderConfig, pid)
    if not p:
        raise not_found("Provider")
    st = get_settings()
    patch = {k: None for k in ("generator_provider_id", "reference_provider_id", "judge_provider_id", "second_judge_provider_id")
             if getattr(st, k) == pid}
    if patch:
        update_settings(patch)
    s.delete(p)
    return {"deleted": True}


@router.post("/providers/{pid}/test")
def test_provider(pid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    p = s.get(ProviderConfig, pid)
    if not p:
        raise not_found("Provider")
    if p.is_external and not get_settings().external_ai_enabled:
        return {"ok": False, "error": "External AI processing is disabled in Settings. The test sends only the text 'Reply with OK.'"}
    from ..config import GenerationDefaults

    try:
        prov = build_provider(p)
        res = prov.chat([{"role": "user", "content": "Reply with OK."}], GenerationDefaults(max_tokens=10, temperature=0), min(p.timeout_s, 60))
        return {"ok": True, "reply": res.text[:200], "latency_ms": res.latency_ms}
    except Exception as e:
        return {"ok": False, "error": str(e)[:500]}
