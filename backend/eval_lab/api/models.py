from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import GenerationDefaults, get_settings
from ..db import get_session
from ..jobs import submit
from ..modellab import hf
from ..modellab import service as svc
from ..modellab.compat import estimate_fit, hardware_info
from ..orm import Job, LLMModel, ModelConfigProfile, ProviderConfig, audit
from ..providers.base import ProviderError
from ..providers.llamacpp import loaded_models
from ..providers.ollama import list_ollama_models
from .common import bad, not_found, row

router = APIRouter(prefix="/api/models")


def _file_integrity(f: Any) -> str:
    prov = f.provenance or {}
    if f.expected_sha256 and f.sha256:
        return "sha256_verified" if f.sha256.lower() == f.expected_sha256.lower() else "mismatch"
    if prov.get("integrity") == "size_only":
        return "size_only"
    if prov.get("integrity") == "sha256":
        return "sha256_verified"
    return "not_verified"


def _installation_state(m: LLMModel, files: list[Any]) -> str:
    if m.runtime != "llamacpp_server":
        return "remote"
    present = next((f for f in files if f.status == "present" and Path(f.path).exists()), None)
    if present:
        integ = _file_integrity(present)
        if integ == "mismatch":
            return "corrupted"
        if m.verification_status in ("load_ok", "test_prompt_ok"):
            return "runtime_loaded"
        if present.managed and integ == "not_verified":
            return "integrity_warning"
        return "installed"
    if any(f.status == "checksum_mismatch" for f in files):
        return "corrupted"
    for f in files:
        p = Path(f.path)
        if svc.quarantined_path(p).exists():
            return "corrupted"
        if p.with_suffix(p.suffix + ".part").exists():
            return "interrupted"
    return "not_downloaded"


def _model_out(m: LLMModel, session: Session | None = None) -> dict[str, Any]:
    d = row(m)
    d["is_external"] = False
    d["provider_name"] = None
    d["provider_base_url"] = None
    if m.runtime == "openai_compat" and m.provider_config_id and session is not None:
        cfg = session.get(ProviderConfig, m.provider_config_id)
        # An unknown provider cannot be shown to be local, so treat it as external.
        d["is_external"] = True if cfg is None else bool(cfg.is_external)
        if cfg is not None:
            d["provider_name"] = cfg.name
            d["provider_base_url"] = cfg.base_url
    files = []
    for f in m.files:
        fd = row(f)
        fd["integrity"] = _file_integrity(f)
        files.append(fd)
    d["files"] = files
    d["size_bytes"] = sum((f.size_bytes or 0) for f in m.files)
    d["installation_state"] = _installation_state(m, m.files)
    present = next((f for f in m.files if f.status == "present"), None)
    d["integrity"] = _file_integrity(present) if present else None
    st = loaded_models.status()
    d["loaded"] = bool(st and st["model_id"] == m.id and st["alive"])
    return d


@router.get("")
def list_models(s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return [_model_out(m, s) for m in s.scalars(select(LLMModel).order_by(LLMModel.created_at.desc()))]


@router.get("/hardware")
def hardware() -> dict[str, Any]:
    return hardware_info(str(get_settings().resolved_models_dir()))


@router.get("/{mid}")
def get_model(mid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    m = s.get(LLMModel, mid)
    if not m:
        raise not_found("Model")
    return _model_out(m, s)


class ImportIn(BaseModel):
    path: str
    name: str | None = None
    licence: str | None = None
    copy_into_managed_dir: bool = False


@router.post("/import")
def import_local(body: ImportIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    p = Path(body.path)
    if not p.is_absolute() or not p.is_file():
        raise bad("Provide the absolute path of an existing model file")
    if body.copy_into_managed_dir:
        raise bad("Copying is disabled to avoid duplicating large files; the model is registered in place.")
    m = svc.register_gguf(s, p, source_type="local_import", name=body.name, managed=False, licence=body.licence,
                          provenance={"imported_from": str(p)})
    return _model_out(m, s)


class RemoteIn(BaseModel):
    runtime: str
    name: str
    remote_model_name: str
    provider_config_id: str | None = None


@router.post("/register-remote")
def register_remote(body: RemoteIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        return _model_out(svc.register_remote(s, runtime=body.runtime, name=body.name, remote_model_name=body.remote_model_name,
                                              provider_config_id=body.provider_config_id), s)
    except ValueError as e:
        raise bad(str(e)) from e


@router.get("/ollama/available")
def ollama_available() -> dict[str, Any]:
    try:
        return {"ok": True, "models": list_ollama_models(get_settings().ollama_url)}
    except Exception as e:
        return {"ok": False, "error": f"Ollama not reachable at {get_settings().ollama_url}: {e}", "models": []}


@router.get("/hf/search")
def hf_search(q: str, gguf_only: bool = True) -> dict[str, Any]:
    if not get_settings().huggingface_enabled:
        raise bad("Hugging Face discovery is disabled in Settings")
    try:
        return {"ok": True, "results": hf.search_models(q, gguf_only)}
    except httpx.HTTPError as e:
        return {"ok": False, "error": f"Could not reach Hugging Face ({e}). Check your internet connection.", "results": []}


@router.get("/hf/details")
def hf_details(repo_id: str) -> dict[str, Any]:
    try:
        d = hf.model_details(repo_id)
    except ValueError as e:
        raise bad(str(e)) from e
    except httpx.HTTPError as e:
        return {"ok": False, "error": f"Could not reach Hugging Face: {e}"}
    s = get_settings()
    for f in d["files"]:
        f["fit"] = estimate_fit(f["size_bytes"], {}, s.generation_defaults.n_ctx, str(s.resolved_models_dir())) if f["support"] == "supported_format" else None
    return {"ok": True, **d}


class DownloadIn(BaseModel):
    url: str | None = None
    repo_id: str | None = None
    filename: str | None = None
    revision: str | None = None
    sha256: str | None = None
    size_bytes: int | None = None
    licence: str | None = None
    name: str | None = None


@router.post("/download")
def download(body: DownloadIn) -> dict[str, Any]:
    url = body.url
    if body.repo_id and body.filename and not url:
        if not hf.REPO_RE.match(body.repo_id):
            raise bad("Invalid repo id")
        url = f"{hf.HF_BASE}/{body.repo_id}/resolve/{body.revision or 'main'}/{body.filename}"
    if not url:
        raise bad("Provide a URL or a repo_id + filename")
    try:
        svc._validate_download_url(url)
    except ValueError as e:
        raise bad(str(e)) from e
    sha = svc.normalize_sha256(body.sha256)
    if body.sha256 and not sha:
        raise bad("The expected SHA-256 must be a 64-character hex digest")
    filename = body.filename or Path(urlparse(url).path).name
    target = svc.download_target(filename, body.repo_id)
    part = target.with_suffix(target.suffix + ".part")
    if target.exists():
        raise bad(f"This model file is already installed at {target}. Delete it from Model Laboratory before downloading again.")
    if body.size_bytes:
        ok, remaining, free = svc.check_download_space(int(body.size_bytes), part, target.parent)
        if not ok:
            raise bad(
                f"Not enough free disk space in {target.parent}: {remaining / 1e9:.2f} GB is still needed "
                f"plus a 64 MB install margin, but only {free / 1e9:.2f} GB is free.")
    params = {**body.model_dump(), "url": url, "sha256": sha}
    _refuse_duplicate(params)
    jid = submit("models.download", params, resumable=True, message=f"Download {filename}")
    return {"job_id": jid}


@router.post("/download/{job_id}/resume")
def resume(job_id: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    j = s.get(Job, job_id)
    if not j or j.kind != "models.download":
        raise not_found("Download job")
    if j.status in ("queued", "running"):
        raise bad("Download is still active")
    p = dict(j.params)
    target = svc.download_target(p.get("filename") or Path(urlparse(p.get("url") or "").path).name, p.get("repo_id"))
    if target.exists():
        raise bad("This model file is already installed; there is nothing to resume.")
    _refuse_duplicate(p)
    return {"job_id": submit("models.download", p, resumable=True, message="Resume download")}


@router.get("/download/{job_id}/diagnostics")
def download_diagnostics(job_id: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    j = s.get(Job, job_id)
    if not j or j.kind not in ("models.download", "models.repair_download"):
        raise not_found("Download job")
    return {"job_id": j.id, "status": j.status, "text": svc.format_download_diagnostics(j)}


@router.post("/download/{job_id}/repair")
def repair(job_id: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    """Repair a quarantined (checksum-mismatch) download in place: only differing byte ranges are
    re-fetched and rewritten, and the file must then match the source SHA-256."""
    j = s.get(Job, job_id)
    if not j or j.kind not in ("models.download", "models.repair_download"):
        raise not_found("Download job")
    if j.status in ("queued", "running"):
        raise bad("Download is still active")
    p = dict(j.params)
    sha = svc.normalize_sha256(p.get("sha256"))
    if not sha or not p.get("size_bytes"):
        raise bad("This download has no authoritative SHA-256 and size, so it cannot be repaired safely")
    p["sha256"] = sha
    target = svc.download_target(p.get("filename") or p["url"].rsplit("/", 1)[-1], p.get("repo_id"))
    if target.exists():
        raise bad("The model file is already installed; there is nothing to repair.")
    if not svc.quarantined_path(target).exists() and not target.with_suffix(target.suffix + ".part").exists():
        raise bad("No quarantined or partial file to repair")
    _refuse_duplicate(p)
    return {"job_id": submit("models.repair_download", p, resumable=True, message="Repair download")}


def _refuse_duplicate(params: dict[str, Any]) -> None:
    from ..db import session_scope

    key = svc.download_key(params)
    with session_scope() as s:
        for j in s.scalars(select(Job).where(Job.kind.in_(["models.download", "models.repair_download"]), Job.status.in_(["queued", "running"]))):
            if svc.download_key(j.params) == key:
                raise bad("This file is already downloading. Wait for it, or pause it before resuming.")


class TestIn(BaseModel):
    prompt: str = "Explain photosynthesis in two sentences for a Form 2 learner."
    generation: dict[str, Any] = {}
    external_consent: bool = False


@router.post("/{mid}/test")
def test(mid: str, body: TestIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    m = s.get(LLMModel, mid)
    if not m:
        raise not_found("Model")
    if m.runtime == "remote_cloud":
        raise bad("This is a remote-cloud identity, not a locally installed model. Run it with the "
                  "Kaggle notebook and import the result file; nothing is loaded on this computer.")
    if m.runtime == "openai_compat" and m.provider_config_id:
        cfg = s.get(ProviderConfig, m.provider_config_id)
        if cfg is None or cfg.is_external:
            where = (cfg.name + " at " + (cfg.base_url or "an external service")) if cfg else "an unknown external service"
            if not get_settings().external_ai_enabled:
                raise bad("External AI processing is disabled in Settings. Enable it explicitly before testing this model.")
            if not body.external_consent:
                raise bad(f"This model is hosted externally ({where}). The test prompt would be sent there; "
                          "confirm per-run consent before testing.")
    params = GenerationDefaults.model_validate({**get_settings().generation_defaults.model_dump(), **body.generation})
    try:
        return svc.test_prompt(s, mid, body.prompt, params)
    except ValueError as e:
        raise bad(str(e)) from e


@router.post("/{mid}/load")
def load(mid: str, body: TestIn | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    m = s.get(LLMModel, mid)
    if not m:
        raise not_found("Model")
    if m.runtime == "remote_cloud":
        return {"ok": False, "error": "Remote-cloud identity only; it is not installed locally. "
                                      "Use the Kaggle notebook and import its result file."}
    if m.runtime != "llamacpp_server":
        return {"ok": True, "note": f"{m.runtime} models are loaded by their own server on first request"}
    active = s.scalar(select(Job).where(Job.resource_key == "inference", Job.status == "running"))
    if active:
        raise bad("An experiment is using the inference runtime; wait for it to finish")
    params = GenerationDefaults.model_validate({**get_settings().generation_defaults.model_dump(), **((body.generation if body else {}) or {})})
    try:
        _, load_ms = svc.provider_for_model(s, m, params)
        if m.verification_status in ("unverified", "metadata_ok"):
            m.verification_status = "load_ok"
        audit(s, "model.load", "model", mid, load_ms=load_ms)
        return {"ok": True, "load_time_ms": load_ms}
    except ProviderError as e:
        m.verification_status = "failed"
        return {"ok": False, "error": str(e)}


@router.post("/unload")
def unload() -> dict[str, Any]:
    loaded_models.unload()
    return {"ok": True}


@router.get("/{mid}/logs")
def logs(mid: str) -> dict[str, Any]:
    from ..config import data_dir

    p = data_dir() / "logs" / f"llama-server-{mid}.log"
    if not p.exists():
        return {"log": ""}
    data = p.read_bytes()[-60000:]
    return {"log": data.decode("utf-8", "replace")}


class DeleteIn(BaseModel):
    delete_file: bool = False


@router.post("/{mid}/delete")
def delete(mid: str, body: DeleteIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        return svc.delete_model(s, mid, body.delete_file)
    except ValueError as e:
        raise bad(str(e)) from e


class ModelPatch(BaseModel):
    name: str | None = None
    publisher: str | None = None
    licence: str | None = None
    version: str | None = None
    notes: str | None = None
    parameter_count: int | None = None


@router.patch("/{mid}")
def patch(mid: str, body: ModelPatch, s: Session = Depends(get_session)) -> dict[str, Any]:
    m = s.get(LLMModel, mid)
    if not m:
        raise not_found("Model")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(m, k, v)
    return _model_out(m, s)


@router.post("/{mid}/recheck")
def recheck(mid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    m = s.get(LLMModel, mid)
    if not m:
        raise not_found("Model")
    f = svc.model_file(m)
    st = get_settings()
    if f:
        p = Path(f.path)
        if not p.exists():
            f.status = "missing"
        else:
            if f.expected_sha256:
                digest = svc.sha256_file(p)
                f.sha256 = digest
                f.status = "present" if digest == f.expected_sha256.lower() else "checksum_mismatch"
                m.verification_status = "metadata_ok" if f.status == "present" else "failed"
            f.size_bytes = p.stat().st_size
        m.compatibility = estimate_fit(f.size_bytes, m.gguf_metadata or {}, st.generation_defaults.n_ctx, str(st.resolved_models_dir()))
    return _model_out(m, s)


# ----------------------------------------------------------------- experiment profiles
class ProfileIn(BaseModel):
    name: str
    model_id: str | None = None
    params: dict[str, Any]


@router.get("/profiles/list")
def profiles(s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return [row(p) for p in s.scalars(select(ModelConfigProfile).order_by(ModelConfigProfile.name))]


@router.post("/profiles")
def create_profile(body: ProfileIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        params = GenerationDefaults.model_validate(body.params).model_dump()
    except Exception as e:
        raise bad(str(e)) from e
    p = ModelConfigProfile(name=body.name, model_id=body.model_id, params=params)
    s.add(p)
    s.flush()
    return row(p)
