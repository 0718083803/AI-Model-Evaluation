"""Model registry, downloads, validation, load/unload and test prompts."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import GenerationDefaults, data_dir, get_settings
from ..db import session_scope, utcnow
from ..jobs import JobCancelled, JobContext, handler
from ..orm import LLMModel, ModelFile, ProviderConfig, audit
from ..providers.base import ChatProvider, ProviderError
from ..providers.llamacpp import LlamaCppProvider, loaded_models
from ..providers.mock import MockProvider
from ..providers.ollama import OllamaProvider
from ..providers.openai_compat import OpenAICompatProvider
from ..secrets import get_secret
from .compat import estimate_fit
from .resources import ResourceBlocked, assess_model_start, runtime_processes
from .gguf import GGUFError, read_gguf

log = logging.getLogger(__name__)
ALLOWED_DOWNLOAD_EXTS = (".gguf",)
SAFE_NAME = re.compile(r"[^A-Za-z0-9._\-]+")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(4 * 1024 * 1024):
            h.update(b)
    return h.hexdigest()


def _apply_gguf_meta(m: LLMModel, meta: dict[str, Any]) -> None:
    m.gguf_metadata = {k: v for k, v in meta.items() if k != "kv"} | {"kv_sample": {k: v for k, v in list(meta.get("kv", {}).items())[:60]}}
    m.architecture = m.architecture or meta.get("architecture")
    m.quantization = m.quantization or meta.get("quantization")
    m.context_length = m.context_length or meta.get("context_length")
    m.parameter_count = m.parameter_count or meta.get("parameter_count")
    m.licence = m.licence or meta.get("licence")
    m.publisher = m.publisher or meta.get("organization")


def register_gguf(session: Session, path: Path, *, source_type: str, name: str | None = None, managed: bool = False,
                  repo_id: str | None = None, source_url: str | None = None, licence: str | None = None,
                  expected_sha256: str | None = None, compute_hash: bool = True, provenance: dict | None = None) -> LLMModel:
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"File not found: {path}")
    if path.suffix.lower() != ".gguf":
        m = LLMModel(name=name or path.name, source_type=source_type, file_format=path.suffix.lower().lstrip("."),
                     verification_status="unsupported_format",
                     notes="Only GGUF models are supported by the current runtimes (llama.cpp / Ollama).")
        session.add(m)
        session.flush()
        return m
    existing = session.scalar(select(ModelFile).where(ModelFile.path == str(path)))
    if existing:
        return existing.model
    m = LLMModel(name=name or path.stem, source_type=source_type, repo_id=repo_id, source_url=source_url, licence=licence,
                 file_format="gguf", runtime="llamacpp_server", installed_at=utcnow(),
                 publisher=repo_id.split("/")[0] if repo_id else None)
    try:
        meta = read_gguf(path)
        _apply_gguf_meta(m, meta)
        m.verification_status = "metadata_ok"
    except GGUFError as e:
        meta = {}
        m.verification_status = "failed"
        m.notes = f"GGUF header could not be read: {e}"
    size = path.stat().st_size
    digest = sha256_file(path) if compute_hash else None
    mf = ModelFile(path=str(path), filename=path.name, size_bytes=size, sha256=digest, expected_sha256=expected_sha256,
                   managed=managed, download_url=source_url, provenance=provenance or {}, status="present")
    if expected_sha256 and digest and expected_sha256.lower() != digest:
        mf.status = "checksum_mismatch"
        m.verification_status = "failed"
        m.notes = (m.notes or "") + " Checksum mismatch against source."
    m.files.append(mf)
    s = get_settings()
    m.compatibility = estimate_fit(size, meta, s.generation_defaults.n_ctx, str(s.resolved_models_dir()))
    session.add(m)
    session.flush()
    audit(session, "model.register", "model", m.id, path=str(path), source=source_type, sha256=digest)
    return m


def register_remote(session: Session, *, runtime: str, name: str, remote_model_name: str, provider_config_id: str | None = None,
                    base_url: str | None = None) -> LLMModel:
    if runtime not in ("ollama", "openai_compat", "mock"):
        raise ValueError("runtime must be ollama, openai_compat or mock (dry-run)")
    if runtime == "openai_compat" and not provider_config_id:
        raise ValueError("An OpenAI-compatible model needs a provider configuration (endpoint)")
    m = LLMModel(name=name, source_type=runtime, runtime=runtime, remote_model_name=remote_model_name,
                 provider_config_id=provider_config_id, file_format="remote", verification_status="unverified",
                 notes=f"Served by {runtime}" + (f" at {base_url}" if base_url else ""))
    if runtime == "mock":
        m.notes = "DRY-RUN placeholder, not a language model. Use only to test the pipeline; its results are excluded from leaderboards."
    if runtime == "ollama":
        m.notes = "Served by the local Ollama daemon. Hardware metrics (RSS) are not captured for Ollama-served models."
    session.add(m)
    session.flush()
    audit(session, "model.register_remote", "model", m.id, runtime=runtime, remote=remote_model_name)
    return m


def model_file(m: LLMModel) -> ModelFile | None:
    return next((f for f in m.files if f.status == "present"), None)


def model_start_assessment(m: LLMModel, params: GenerationDefaults, allow_foreign_runtime: bool = False) -> dict[str, Any]:
    """Resource assessment for loading ``m`` now (see modellab/resources.py)."""
    mf = model_file(m)
    st = loaded_models.status() or {}
    if m.runtime != "llamacpp_server":
        return {"allowed": True, "reasons": [], "warnings": [f"{m.runtime} manages its own memory; not assessed"],
                "runtime_processes": runtime_processes(loaded_models.owned_pid())}
    if loaded_models.is_loaded(m.id, params):
        return {"allowed": True, "reasons": [], "warnings": [], "already_loaded": True,
                "runtime_processes": runtime_processes(loaded_models.owned_pid())}
    return assess_model_start(mf.size_bytes if mf else None, m.gguf_metadata or {}, params.n_ctx,
                              owned_pid=loaded_models.owned_pid(), owned_rss_mb=st.get("rss_mb"),
                              allow_foreign_runtime=allow_foreign_runtime)


def provider_for_model(session: Session, m: LLMModel, params: GenerationDefaults, log_path: Path | None = None, *,
                       resource_check: bool = True, allow_foreign_runtime: bool = False) -> tuple[ChatProvider, float | None]:
    """Returns (provider, load_time_ms). Loads llama-server if needed (single resident model).

    Before a new llama-server is started, the conservative resource gate must pass."""
    if m.runtime == "llamacpp_server":
        binary = get_settings().llama_server_path
        if not binary:
            raise ProviderError("Set the path to llama.cpp's llama-server executable in Settings first")
        mf = model_file(m)
        if not mf:
            raise ProviderError("Model file is missing")
        if m.verification_status in ("unsupported_format", "retired") or mf.status != "present":
            raise ProviderError(f"Model is not usable (status {m.verification_status}, file {mf.status})")
        if resource_check and not loaded_models.is_loaded(m.id, params):
            a = model_start_assessment(m, params, allow_foreign_runtime)
            if not a["allowed"]:
                raise ResourceBlocked(a)
        srv, fresh = loaded_models.load(m.id, binary, mf.path, params, log_path or data_dir() / "logs" / f"llama-server-{m.id}.log")
        return LlamaCppProvider(m.name, srv), (srv.load_time_ms if fresh else None)
    if m.runtime == "ollama":
        return OllamaProvider(m.name, get_settings().ollama_url, m.remote_model_name or m.name), None
    if m.runtime == "openai_compat":
        cfg = session.get(ProviderConfig, m.provider_config_id) if m.provider_config_id else None
        if not cfg or not cfg.base_url:
            raise ProviderError("Provider configuration missing for this model")
        if cfg.is_external and not get_settings().external_ai_enabled:
            raise ProviderError(
                "External AI processing is disabled in Settings. Enable it explicitly, or configure a local provider."
            )
        return OpenAICompatProvider(m.name, cfg.base_url, m.remote_model_name or "", api_key=get_secret(cfg.api_key_ref),
                                    is_external=cfg.is_external, send_llamacpp_extras=bool(cfg.extra.get("llamacpp_extras")),
                                    max_retries=cfg.max_retries), None
    if m.runtime == "mock":
        return MockProvider(m.name), None
    raise ProviderError(f"Unsupported runtime {m.runtime}")


def test_prompt(session: Session, model_id: str, prompt: str, params: GenerationDefaults) -> dict[str, Any]:
    m = session.get(LLMModel, model_id)
    if not m:
        raise ValueError("Model not found")
    try:
        prov, load_ms = provider_for_model(session, m, params)
        res = prov.chat([{"role": "user", "content": prompt}], params, get_settings().default_request_timeout_s)
        m.verification_status = "test_prompt_ok" if res.text.strip() else "load_ok"
        out = {"ok": True, "text": res.text, "ttft_ms": res.ttft_ms, "latency_ms": res.latency_ms, "tokens": res.completion_tokens,
               "tokens_per_s": res.tokens_per_s, "token_count_method": res.token_count_method, "peak_rss_mb": res.peak_rss_mb,
               "load_time_ms": load_ms}
    except ResourceBlocked as e:  # not a model failure: the computer cannot safely run it right now
        out = {"ok": False, "blocked": True, "error": str(e), "assessment": e.assessment}
    except ProviderError as e:
        m.verification_status = "failed"
        out = {"ok": False, "error": str(e)}
    audit(session, "model.test_prompt", "model", model_id, ok=out["ok"])
    return out


def delete_model(session: Session, model_id: str, delete_file: bool) -> dict[str, Any]:
    m = session.get(LLMModel, model_id)
    if not m:
        raise ValueError("Model not found")
    st = loaded_models.status()
    if st and st["model_id"] == model_id:
        loaded_models.unload()
    removed = []
    if delete_file:
        for f in m.files:
            # only ever delete files inside the managed models directory
            p = Path(f.path)
            try:
                inside = p.resolve().is_relative_to(get_settings().resolved_models_dir().resolve())
            except OSError:
                inside = False
            if f.managed and inside and p.exists():
                p.unlink()
                removed.append(str(p))
    from ..orm import ExperimentModel

    used = session.scalar(select(ExperimentModel.id).where(ExperimentModel.model_id == model_id))
    if used:
        m.verification_status = "retired"
        for f in m.files:
            f.status = "missing" if str(f.path) in removed else f.status
        audit(session, "model.retire", "model", model_id, removed_files=removed)
        return {"retired": True, "removed_files": removed, "note": "Model is referenced by experiments, so its record is kept."}
    session.delete(m)
    audit(session, "model.delete", "model", model_id, removed_files=removed)
    return {"deleted": True, "removed_files": removed}


# ------------------------------------------------------------------ downloads
MAX_NETWORK_RETRIES = 8
MAX_HTTP_RETRIES = 5
FILE_LOCK_RETRIES = 6
INSTALL_MARGIN_BYTES = 64 * 1024 * 1024
RETRYABLE_HTTP = {408, 425, 429, 500, 502, 503, 504}


class DownloadError(RuntimeError):
    """A download failure with a stable category for diagnostics and the UI."""

    def __init__(self, message: str, category: str = "download") -> None:
        super().__init__(message)
        self.category = category


def normalize_sha256(value: Any) -> str | None:
    v = value.strip().lower() if isinstance(value, str) else ""
    return v if SHA256_RE.fullmatch(v) else None


def sanitize_url(url: str) -> str:
    """Drop the query string: signed CDN URLs carry credentials there and must never be logged."""
    u = urlparse(url or "")
    return f"{u.scheme}://{u.netloc}{u.path}" if u.netloc else "(invalid URL)"


def _parse_content_range(value: str | None) -> tuple[int | None, int | None, int | None]:
    m = re.match(r"bytes\s+(\d+)-(\d+)/(\d+|\*)$", (value or "").strip())
    if not m:
        return None, None, None
    return int(m.group(1)), int(m.group(2)), (None if m.group(3) == "*" else int(m.group(3)))


def _parse_unsatisfied_total(value: str | None) -> int | None:
    m = re.match(r"bytes\s+\*/(\d+)$", (value or "").strip())
    return int(m.group(1)) if m else None


def _retry_after_seconds(value: str | None) -> int | None:
    try:
        return max(0, int(value)) if value is not None else None
    except (TypeError, ValueError):
        return None


def check_download_space(expected_size: int | None, part_path: Path, directory: Path) -> tuple[bool, int, int]:
    """Returns (ok, remaining_bytes, free_bytes) with a conservative install margin."""
    try:
        free = shutil.disk_usage(directory).free
    except OSError:
        return True, 0, 0
    have = part_path.stat().st_size if part_path.exists() else 0
    remaining = max(0, (expected_size or 0) - have)
    ok = expected_size is None or remaining + INSTALL_MARGIN_BYTES <= free
    return ok, remaining, free


def _safe_replace(src: Path, dst: Path) -> None:
    """Atomic rename with retries for Windows file locks (antivirus, indexer, loaded model)."""
    last: OSError | None = None
    for attempt in range(FILE_LOCK_RETRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError as e:
            last = e
            time.sleep(min(0.25 * (2 ** attempt), 3.0))
    raise DownloadError(
        f"Windows blocked the final rename to {dst} ({last}). Close any program using the file or "
        f"exclude the models folder from antivirus scanning, then press Resume. The verified file is kept at {src}.",
        "file_lock",
    )


def _log_diagnostics(diag: dict[str, Any], *, status: str) -> None:
    log.info("model_download status=%s %s", status, json.dumps(diag, default=str, sort_keys=True))


def _validate_download_url(url: str) -> None:
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.netloc:
        raise ValueError("Only http(s) URLs are allowed")
    name = Path(u.path).name.lower()
    if not name.endswith(ALLOWED_DOWNLOAD_EXTS):
        raise ValueError("Only .gguf model files can be downloaded (no scripts, archives or other repository files)")


def download_target(filename: str, repo_id: str | None) -> Path:
    sub = SAFE_NAME.sub("_", repo_id.replace("/", "__")) if repo_id else "direct"
    d = get_settings().resolved_models_dir() / sub
    d.mkdir(parents=True, exist_ok=True)
    return d / SAFE_NAME.sub("_", Path(filename).name)


_ACTIVE_DOWNLOADS: set[str] = set()
_ACTIVE_LOCK = threading.Lock()


def download_key(params: dict[str, Any]) -> str:
    """Identifies the target file of a download job (used to forbid concurrent writers)."""
    url = params.get("url") or ""
    return str(download_target(params.get("filename") or Path(urlparse(url).path).name, params.get("repo_id"))).lower()


@handler("models.download")
def _job_download(ctx: JobContext) -> dict[str, Any]:
    p = ctx.params
    url: str = p["url"]
    _validate_download_url(url)
    target = download_target(p.get("filename") or Path(urlparse(url).path).name, p.get("repo_id"))
    part = target.with_suffix(target.suffix + ".part")
    ctx.diagnostics.update({
        "model_name": p.get("name"),
        "repo_id": p.get("repo_id"),
        "filename": target.name,
        "url": sanitize_url(url),
        "expected_size_bytes": p.get("size_bytes"),
        "expected_sha256": normalize_sha256(p.get("sha256")),
        "resume_from_bytes": part.stat().st_size if part.exists() and not target.exists() else 0,
        "started_at": utcnow().isoformat(),
    })
    key = str(target).lower()
    with _ACTIVE_LOCK:
        if key in _ACTIVE_DOWNLOADS:
            raise DownloadError("Another download or repair of this file is already running; this duplicate "
                                "was stopped to protect the partial file.", "duplicate")
        _ACTIVE_DOWNLOADS.add(key)
    try:
        return _download_to(ctx, p, url, target)
    except DownloadError as e:
        ctx.diagnostics.update(error_category=e.category, error_message=str(e))
        _log_diagnostics(ctx.diagnostics, status="failed")
        raise
    except JobCancelled:
        ctx.diagnostics.update(error_category="cancelled", error_message="Paused by user")
        _log_diagnostics(ctx.diagnostics, status="paused")
        raise
    except Exception as e:
        ctx.diagnostics.update(error_category="unexpected", error_message=f"{type(e).__name__}: {e}")
        _log_diagnostics(ctx.diagnostics, status="failed")
        raise
    finally:
        with _ACTIVE_LOCK:
            _ACTIVE_DOWNLOADS.discard(key)


def _download_to(ctx: JobContext, p: dict[str, Any], url: str, target: Path, *,
                  client_factory: Any = None) -> dict[str, Any]:
    part = target.with_suffix(target.suffix + ".part")
    expected_size = int(p["size_bytes"]) if p.get("size_bytes") else None
    raw_sha = p.get("sha256")
    expected_sha = normalize_sha256(raw_sha)
    if raw_sha and not expected_sha:
        raise DownloadError("The expected SHA-256 is not a 64-character hex digest; refusing to compare the "
                            "file against an unrelated identifier.", "bad_checksum")
    if target.exists():
        raise DownloadError(f"File already exists: {target}. It was not overwritten.", "already_exists")
    if part.exists() and expected_size is not None and part.stat().st_size > expected_size:
        log.warning("Discarding oversized partial file %s (%s > %s bytes)", part, part.stat().st_size, expected_size)
        part.unlink()
    base_headers: dict[str, str] = {}
    host = (urlparse(url).hostname or "").lower()
    if host == "huggingface.co" or host.endswith(".huggingface.co"):
        tok = get_secret("huggingface_token")
        if tok:
            base_headers["Authorization"] = f"Bearer {tok}"
    make_client = client_factory or (lambda: httpx.Client(timeout=httpx.Timeout(60, connect=20), follow_redirects=True))
    diag = ctx.diagnostics
    diag.update({
        "expected_size_bytes": expected_size,
        "expected_sha256": expected_sha,
        "checksum_type": "sha256" if expected_sha else "size_only",
        "resume_offset_bytes": 0,
        "http_status": None,
        "redirect_count": 0,
        "downloaded_bytes": 0,
    })
    t0 = time.monotonic()
    started_at = part.stat().st_size if part.exists() else 0
    attempt = http_attempt = range_restarts = 0
    while True:
        have = part.stat().st_size if part.exists() else 0
        if expected_size is not None:
            if have > expected_size:
                raise DownloadError(f"Partial file is larger than expected ({have} > {expected_size} bytes); "
                                    "it is corrupt and must be restarted.", "size_mismatch")
            if have == expected_size:
                break
        diag["downloaded_bytes"] = have
        if have:
            diag["resume_offset_bytes"] = have
        headers = dict(base_headers)
        if have:
            headers["Range"] = f"bytes={have}-"
        ctx.update(have, expected_size, "Connecting…" if not attempt else
                   f"Connection dropped; resuming from {have / 1048576:.0f} MB (retry {attempt}/{MAX_NETWORK_RETRIES})", force=True)
        try:
            with make_client() as c:
                with c.stream("GET", url, headers=headers) as r:
                    diag["http_status"] = r.status_code
                    diag["redirect_count"] = len(r.history)
                    if r.status_code == 416:
                        total = _parse_unsatisfied_total(r.headers.get("content-range"))
                        if expected_size is None and total:
                            expected_size = total
                        if expected_size is not None and total is not None and total != expected_size:
                            raise DownloadError(
                                f"The remote file is {total} bytes but {expected_size} bytes were expected; "
                                "the model metadata no longer matches the server. Partial file kept.", "size_mismatch")
                        if expected_size is not None and have == expected_size:
                            break  # already complete locally; verify below
                        raise DownloadError(
                            f"Server rejected the resume offset {have} (HTTP 416) and the partial file is not the "
                            f"expected size ({have} of {expected_size or '?'} bytes). The partial file is kept; "
                            "restart the download to fetch it from the beginning.",
                            "http_416",
                        )
                    if r.status_code in (401, 403):
                        # A signed CDN link may have expired. Re-requesting the original repository URL
                        # obtains a fresh redirect; retry a few times before reporting a permission error.
                        http_attempt += 1
                        if http_attempt <= MAX_HTTP_RETRIES:
                            diag["expired_link_retries"] = http_attempt
                            for _ in range(min(http_attempt, 3)):
                                ctx.check_cancelled()
                                time.sleep(1)
                            continue
                        raise DownloadError(
                            f"HTTP {r.status_code}: access denied. The link may have expired or the repository "
                            "may require a Hugging Face token (Settings -> Secrets).", "http_403")
                    if r.status_code == 404:
                        raise DownloadError("HTTP 404: the model file does not exist at this address.", "http_404")
                    if r.status_code in RETRYABLE_HTTP:
                        http_attempt += 1
                        if http_attempt > MAX_HTTP_RETRIES:
                            raise DownloadError(
                                f"HTTP {r.status_code}: the server kept rejecting the download "
                                f"(retried {MAX_HTTP_RETRIES} times). Partial file kept.", 
                                "http_5xx" if r.status_code >= 500 else "http_429")
                        delay = _retry_after_seconds(r.headers.get("retry-after")) or min(2 ** http_attempt, 30)
                        for _ in range(int(delay)):
                            ctx.check_cancelled()
                            time.sleep(1)
                        continue
                    if r.status_code not in (200, 206):
                        raise DownloadError(f"Download failed: unexpected HTTP {r.status_code}.", f"http_{r.status_code}")
                    if r.status_code == 200 and have:
                        # The server ignored Range. Restart safely instead of appending a second full copy.
                        range_restarts += 1
                        diag["range_ignored"] = True
                        if range_restarts > 2:
                            raise DownloadError("The server repeatedly ignored Range requests; the download was "
                                                "restarted to avoid corrupting the file.", "range_ignored")
                        log.warning("Server returned HTTP 200 for a Range request; restarting %s from byte 0", target.name)
                        part.unlink(missing_ok=True)
                        have = 0
                        diag["resume_offset_bytes"] = 0
                    if r.status_code == 206:
                        start, _end, total = _parse_content_range(r.headers.get("content-range"))
                        if start is None:
                            raise DownloadError("Server returned HTTP 206 without a valid Content-Range header; "
                                                "refusing to append unverified bytes.", "range_mismatch")
                        if expected_size is not None and total is not None and total != expected_size:
                            raise DownloadError(f"The remote file size changed: server reports {total} bytes, "
                                                f"expected {expected_size}.", "size_changed")
                        if expected_size is None and total is not None:
                            expected_size = total
                            diag["expected_size_bytes"] = expected_size
                        if start != have:
                            range_restarts += 1
                            log.warning("Server resumed at byte %s but %s bytes are present; discarding the partial file",
                                        start, have)
                            part.unlink(missing_ok=True)
                            if range_restarts > 2:
                                raise DownloadError("The server keeps returning an incorrect resume offset; the "
                                                    "download was restarted to avoid corrupting the file.", "range_mismatch")
                            continue
                    if expected_size is None:
                        cl = r.headers.get("content-length")
                        if cl and cl.isdigit():
                            expected_size = int(cl) + (have if r.status_code == 206 else 0)
                            diag["expected_size_bytes"] = expected_size
                    total = expected_size
                    ctx.update(have, total, f"Downloading {target.name}", force=True)
                    last_report = 0.0
                    with open(part, "ab" if have else "wb") as f:
                        for chunk in r.iter_bytes():
                            f.write(chunk)
                            have += len(chunk)
                            diag["downloaded_bytes"] = have
                            now = time.monotonic()
                            if now - last_report >= 0.5:
                                last_report = now
                                speed = (have - started_at) / max(1e-3, now - t0) / 1048576
                                ctx.update(have, total, f"{have / 1048576:.1f} MB / {(total or have) / 1048576:.1f} MB ({speed:.2f} MB/s)")
                                if ctx.cancelled():
                                    raise JobCancelled()
                        f.flush()
                        os.fsync(f.fileno())
                    attempt = 0
                    http_attempt = 0
        except JobCancelled:
            raise
        except DownloadError:
            raise
        except httpx.TransportError as e:
            attempt += 1
            kept = part.stat().st_size if part.exists() else 0
            if attempt > MAX_NETWORK_RETRIES:
                raise DownloadError(
                    f"Network kept failing ({type(e).__name__}: {e}). {kept} bytes are kept; press Resume to continue.",
                    "network") from e
            for _ in range(min(5 * attempt, 30)):
                ctx.check_cancelled()
                time.sleep(1)
    size = part.stat().st_size if part.exists() else 0
    ctx.update(size, expected_size or size, "Download complete — verifying integrity…", force=True)
    digest = sha256_file(part)
    diag.update({"requested_size_bytes": expected_size, "actual_size_bytes": size,
                 "calculated_sha256": digest, "verified_at": utcnow().isoformat()})
    if expected_sha and digest != expected_sha:
        bad = quarantined_path(target)
        _safe_replace(part, bad)
        diag.update(verification_result="sha256_mismatch", install_state="corrupted")
        raise DownloadError(
            f"SHA-256 mismatch: the downloaded file ({digest}) does not match the source checksum "
            f"({expected_sha}); it was quarantined as {bad.name}.", "checksum_mismatch")
    diag["verification_result"] = "sha256_verified" if expected_sha else "size_only"
    if not expected_sha:
        diag["integrity_note"] = "No authoritative checksum was available; only the size was verified."
    try:
        read_gguf(part, read_tensors=False)
    except GGUFError as e:
        invalid = target.with_suffix(target.suffix + ".invalid")
        _safe_replace(part, invalid)
        diag["install_state"] = "corrupted"
        raise DownloadError(f"The downloaded file is not a structurally valid GGUF model ({e}); "
                            f"it was kept as {invalid.name}.", "invalid_gguf")
    ctx.update(size, size, "Installing…", force=True)
    _safe_replace(part, target)
    diag.update({"final_path": str(target), "install_state": "installing", "installed_at": utcnow().isoformat()})
    try:
        with session_scope() as s:
            m = register_gguf(s, target, source_type="huggingface" if p.get("repo_id") else "direct_url",
                              name=p.get("name"), managed=True, repo_id=p.get("repo_id"), source_url=sanitize_url(url),
                              licence=p.get("licence"), expected_sha256=expected_sha, compute_hash=False,
                              provenance={"url": sanitize_url(url), "repo_id": p.get("repo_id"),
                                          "revision": p.get("revision"), "downloaded_at": utcnow().isoformat(),
                                          "sha256_verified": bool(expected_sha),
                                          "integrity": "sha256" if expected_sha else "size_only",
                                          "expected_size_bytes": expected_size, "actual_size_bytes": size,
                                          "http_status": diag.get("http_status"),
                                          "redirect_count": diag.get("redirect_count")})
            for f in m.files:
                f.sha256 = digest
            mid = m.id
    except Exception as e:
        diag.update(error_category="db_error", install_state="installed_unregistered")
        raise DownloadError(
            f"The file was verified and moved to {target}, but the model registry update failed: {e}. "
            "The file is intact and will be recovered automatically on the next application start.", "db_error") from e
    diag.update(install_state="installed", model_id=mid)
    _log_diagnostics(diag, status="completed")
    return {"model_id": mid, "path": str(target), "sha256": digest, "expected_sha256": expected_sha,
            "size_bytes": size, "checksum_verified": bool(expected_sha),
            "integrity": "sha256" if expected_sha else "size_only", "install_state": "installed",
            "message": f"Downloaded {target.name}" + (" — SHA-256 verified and installed" if expected_sha else
                                                      " — size verified and installed (no source checksum available)")}


# ------------------------------------------------------------------ repair of quarantined downloads
REPAIR_BLOCK = 4 * 1024 * 1024


def quarantined_path(target: Path) -> Path:
    return target.with_suffix(target.suffix + ".checksum-mismatch")  # matches _download_to quarantine name


def repair_download(ctx: JobContext | None, url: str, target: Path, expected_sha256: str, expected_size: int,
                    start_offset: int = 0, stop_after_clean_blocks: int = 8,
                    client_factory: Any = None) -> dict[str, Any]:
    """Repair a quarantined download in place instead of downloading a second copy.

    The remote file is re-fetched with Range requests from ``start_offset`` and compared block by
    block with the local bytes; only differing blocks are rewritten. Once a corrupt region has
    been repaired and ``stop_after_clean_blocks`` consecutive blocks match again, the whole file
    is hashed: if it matches the source SHA-256 the repair stops early, otherwise comparison
    continues to the end of the file. The full SHA-256 check is the only success criterion.
    """
    expected_sha256 = expected_sha256.lower()
    bad = quarantined_path(target)
    part = target.with_suffix(target.suffix + ".part")
    if target.exists():
        raise ValueError(f"File already exists: {target}")
    if bad.exists() and not part.exists():
        os.replace(bad, part)
    if not part.exists():
        raise ValueError("No quarantined or partial file to repair")
    if part.stat().st_size < expected_size:
        with open(part, "r+b") as f:  # extend with zeros; the comparison will rewrite those blocks
            f.truncate(expected_size)
    elif part.stat().st_size > expected_size:
        with open(part, "r+b") as f:
            f.truncate(expected_size)
    make_client = client_factory or (lambda: httpx.Client(timeout=httpx.Timeout(60, connect=20), follow_redirects=True))
    headers: dict[str, str] = {}
    if "huggingface.co" in urlparse(url).netloc:
        tok = get_secret("huggingface_token")
        if tok:
            headers["Authorization"] = f"Bearer {tok}"

    offset = (max(0, start_offset) // REPAIR_BLOCK) * REPAIR_BLOCK
    stats = {"fetched_bytes": 0, "rewritten_bytes": 0, "rewritten_blocks": 0, "early_stop": False, "passes": 0}
    attempt = 0

    def progress(msg: str) -> None:
        if ctx:
            ctx.update(offset, expected_size, msg)
            if ctx.cancelled():
                raise JobCancelled()

    def full_hash_ok() -> bool:
        return sha256_file(part) == expected_sha256

    if full_hash_ok():
        _safe_replace(part, target)
        return {**stats, "sha256": expected_sha256, "verified": True, "message": "File already matched the source checksum"}

    while offset < expected_size:
        stats["passes"] += 1
        seen_bad, clean_run = False, 0
        try:
            with make_client() as c, open(part, "r+b") as f:
                with c.stream("GET", url, headers={**headers, "Range": f"bytes={offset}-"}) as r:
                    if r.status_code != 206:
                        raise RuntimeError(f"Server did not honour a range request (HTTP {r.status_code}); repair needs ranged downloads")
                    buf = bytearray()
                    stop = False
                    for chunk in r.iter_bytes():
                        buf += chunk
                        stats["fetched_bytes"] += len(chunk)
                        while len(buf) >= REPAIR_BLOCK or (buf and offset + len(buf) >= expected_size):
                            n = min(REPAIR_BLOCK, len(buf), expected_size - offset)
                            remote = bytes(buf[:n])
                            del buf[:n]
                            f.seek(offset)
                            local = f.read(n)
                            if local != remote:
                                f.seek(offset)
                                f.write(remote)
                                stats["rewritten_bytes"] += n
                                stats["rewritten_blocks"] += 1
                                seen_bad, clean_run = True, 0
                            else:
                                clean_run += 1
                            offset += n
                            progress(f"Repairing: checked {offset / 1048576:.0f} MB, rewrote {stats['rewritten_bytes'] / 1048576:.0f} MB")
                            if offset >= expected_size:
                                stop = True
                                break
                            if seen_bad and clean_run >= stop_after_clean_blocks:
                                stop = True
                                break
                        if stop:
                            break
        except (httpx.TransportError, httpx.RemoteProtocolError) as e:
            attempt += 1
            if attempt > MAX_NETWORK_RETRIES:
                raise RuntimeError(f"Network kept failing during repair ({e}); progress is kept, run repair again") from e
            time.sleep(min(5 * attempt, 30))
            continue
        if seen_bad and offset < expected_size:
            if full_hash_ok():
                stats["early_stop"] = True
                break
            # more corruption further on: keep comparing from here
    ok = full_hash_ok()
    if not ok and start_offset > 0:
        # the region before start_offset was assumed clean; verify it too before giving up
        return repair_download(ctx, url, target, expected_sha256, expected_size, 0, stop_after_clean_blocks, client_factory)
    if not ok:
        os.replace(part, bad)
        raise RuntimeError("File still does not match the source SHA-256 after repair; it was quarantined again")
    _safe_replace(part, target)
    return {**stats, "sha256": expected_sha256, "verified": True,
            "message": f"Repaired {target.name}: re-fetched {stats['fetched_bytes'] / 1048576:.0f} MB, rewrote {stats['rewritten_bytes'] / 1048576:.0f} MB; SHA-256 verified"}


@handler("models.repair_download")
def _job_repair_download(ctx: JobContext) -> dict[str, Any]:
    p = ctx.params
    url = p["url"]
    _validate_download_url(url)
    target = download_target(p.get("filename") or Path(urlparse(url).path).name, p.get("repo_id"))
    sha = normalize_sha256(p.get("sha256"))
    if not sha or not p.get("size_bytes"):
        raise ValueError("Repair needs an authoritative 64-character SHA-256 and the file size")
    ctx.diagnostics.update({
        "model_name": p.get("name"), "repo_id": p.get("repo_id"), "filename": target.name,
        "url": sanitize_url(url), "expected_size_bytes": int(p["size_bytes"]),
        "expected_sha256": sha, "checksum_type": "sha256", "started_at": utcnow().isoformat(),
    })
    key = str(target).lower()
    with _ACTIVE_LOCK:
        if key in _ACTIVE_DOWNLOADS:
            raise DownloadError("Another download or repair of this file is already running", "duplicate")
        _ACTIVE_DOWNLOADS.add(key)
    try:
        res = repair_download(ctx, url, target, sha, int(p["size_bytes"]), int(p.get("start_offset") or 0))
    except Exception as e:
        ctx.diagnostics.update(error_category="repair_failed", error_message=str(e))
        _log_diagnostics(ctx.diagnostics, status="failed")
        raise
    finally:
        with _ACTIVE_LOCK:
            _ACTIVE_DOWNLOADS.discard(key)
    with session_scope() as s:
        m = register_gguf(s, target, source_type="huggingface" if p.get("repo_id") else "direct_url", name=p.get("name"),
                          managed=True, repo_id=p.get("repo_id"), source_url=sanitize_url(url), licence=p.get("licence"),
                          expected_sha256=sha, compute_hash=False,
                          provenance={"url": sanitize_url(url), "repo_id": p.get("repo_id"),
                                      "revision": p.get("revision"), "downloaded_at": utcnow().isoformat(),
                                      "sha256_verified": True, "integrity": "sha256", "repaired": res})
        for f in m.files:
            f.sha256 = res["sha256"]
        res["model_id"] = m.id
    ctx.diagnostics.update(verification_result="sha256_verified", install_state="installed",
                           actual_size_bytes=int(p["size_bytes"]), final_path=str(target),
                           calculated_sha256=res["sha256"])
    _log_diagnostics(ctx.diagnostics, status="completed")
    return res


def reconcile_managed_models() -> dict[str, int]:
    """Register GGUF files present in the managed models folder but missing from the registry.

    Covers the window where the verified file has been moved into place but the SQLite
    transaction did not commit (crash, Windows lock, database error). It never hashes large
    files at start-up, never deletes anything, and leaves integrity marked as not verified
    until the user runs a re-check or a test prompt.
    """
    root = get_settings().resolved_models_dir().resolve()
    with session_scope() as s:
        known = {str(Path(p).resolve()).lower() for p in s.scalars(select(ModelFile.path))}
    recovered = 0
    try:
        candidates = sorted(root.rglob("*.gguf"))
    except OSError:
        log.exception("Could not scan the managed models folder for recovery")
        return {"recovered": 0}
    for path in candidates:
        try:
            resolved = str(path.resolve())
        except OSError:
            continue
        if resolved.lower() in known:
            continue
        try:
            with session_scope() as s:
                m = register_gguf(s, path, source_type="recovered", managed=True, compute_hash=False,
                                  provenance={"recovered_from_disk": True,
                                              "recovered_at": utcnow().isoformat(),
                                              "integrity": "not_verified"})
                m.notes = ((m.notes + " ") if m.notes else "") + (
                    "Recovered from the managed models folder after an interrupted installation; "
                    "run Re-check or a test prompt to verify it.")
            recovered += 1
            log.info("Recovered unregistered model file %s", path)
        except Exception:
            log.exception("Could not register recovered model file %s", path)
    return {"recovered": recovered}


def format_download_diagnostics(job: Any) -> str:
    """Human-readable, copyable report. Signed URL query strings and tokens are never included."""
    p = job.params or {}
    r = job.result or {}
    d = r.get("diagnostics") or {}

    def val(*keys: str, default: Any = "—") -> Any:
        for k in keys:
            v = d.get(k)
            if v not in (None, ""):
                return v
        return default

    first_error = (job.error or "").splitlines()[0] if job.error else None
    lines = [
        "Eval Lab — model download diagnostics",
        f"Job: {job.id} ({job.kind})",
        f"Status: {job.status}",
        f"Created: {job.created_at}",
        f"Started: {job.started_at or '—'}",
        f"Finished: {job.finished_at or '—'}",
        f"Model: {val('model_name', default=p.get('name') or '—')}",
        f"Repository: {val('repo_id', default=p.get('repo_id') or '—')}",
        f"Filename: {val('filename', default=p.get('filename') or '—')}",
        f"URL (query removed): {sanitize_url(p.get('url') or d.get('url') or '')}",
        f"Expected size: {val('requested_size_bytes', 'expected_size_bytes', default=p.get('size_bytes') or '—')} bytes",
        f"Actual size: {val('actual_size_bytes')} bytes",
        f"Downloaded bytes: {val('downloaded_bytes', default=job.progress or 0)}",
        f"HTTP status: {val('http_status')}",
        f"Redirects followed: {val('redirect_count')}",
        f"Resume offset: {val('resume_offset_bytes')}",
        f"Checksum type: {val('checksum_type', default=('sha256' if p.get('sha256') else 'size only / none'))}",
        f"Expected SHA-256: {val('expected_sha256', default=p.get('sha256') or '—')}",
        f"Calculated SHA-256: {val('calculated_sha256')}",
        f"Verification result: {val('verification_result')}",
        f"Installation state: {val('install_state', default=job.status)}",
        f"Final path: {val('final_path')}",
        f"Error category: {val('error_category')}",
        f"Error: {val('error_message', default=first_error or '—')}",
    ]
    return "\n".join(str(line) for line in lines)
