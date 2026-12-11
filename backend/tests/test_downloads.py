"""Model download reliability tests.

Everything here runs against a local, deterministic HTTP server; no internet is used.
The download core is exercised directly (``_download_to``) with a fake job context so that
each HTTP behaviour can be reproduced exactly.
"""
from __future__ import annotations

import hashlib
import http.server
import os
import threading
from pathlib import Path

import pytest

from nexora_eval.jobs import JobCancelled
from nexora_eval.modellab import service as ms
from nexora_eval.modellab.gguf import write_test_gguf


# ------------------------------------------------------------------ fake job context
class Ctx:
    def __init__(self) -> None:
        self.diagnostics: dict = {}
        self.progress = 0
        self.total = None
        self.message = ""
        self.cancel = False
        self.updates = 0

    def update(self, progress=None, total=None, message=None, force=False):
        self.updates += 1
        if progress is not None:
            self.progress = progress
        if total is not None:
            self.total = total
        if message is not None:
            self.message = message

    def cancelled(self) -> bool:
        return self.cancel

    def check_cancelled(self) -> None:
        if self.cancel:
            raise JobCancelled("test cancel")


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    """Retry back-off must not slow the suite down."""
    monkeypatch.setattr(ms.time, "sleep", lambda *_a, **_k: None)


# ------------------------------------------------------------------ local HTTP server
class State:
    def __init__(self) -> None:
        self.payload = b""
        self.requests: list[dict] = []
        self.range_support = True
        self.status_queue: list[int] = []
        self.force_status: int | None = None
        self.retry_after: int | None = None
        self.drop_after: int | None = None
        self.redirect_mode = False
        self.signed_hits = 0
        self.range_start_override: int | None = None
        self.override_once = False
        self.suppress_206_range = False
        self.lock = threading.Lock()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *_a):
        pass

    def _send(self, code: int, body: bytes = b"", headers: dict | None = None) -> None:
        st: State = self.server.state
        try:
            self.send_response(code)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            with st.lock:
                drop = st.drop_after
                if drop is not None:
                    st.drop_after = None
            if drop is not None and len(body) > drop:
                self.wfile.write(body[:drop])
                self.wfile.flush()
                self.close_connection = True
                try:
                    self.connection.close()
                except OSError:
                    pass
                return
            self.wfile.write(body)
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            self.close_connection = True

    def _redirect(self, location: str) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):  # noqa: N802
        st: State = self.server.state
        path = self.path.split("?")[0]
        with st.lock:
            st.requests.append({"path": self.path, "range": self.headers.get("Range"),
                                "auth": self.headers.get("Authorization")})
        if st.redirect_mode:
            if path.startswith("/resolve"):
                self._redirect("/signed?token=SECRET")
                return
            if path.startswith("/signed"):
                with st.lock:
                    st.signed_hits += 1
                    hit = st.signed_hits
                if hit == 1:
                    self._send(403, b"expired signature")
                else:
                    self._redirect("/blob")
                return
        with st.lock:
            forced = st.status_queue.pop(0) if st.status_queue else st.force_status
        if forced:
            headers = {}
            if forced == 416:
                headers["Content-Range"] = f"bytes */{len(st.payload)}"
            if st.retry_after is not None:
                headers["Retry-After"] = str(st.retry_after)
            self._send(forced, b"error", headers)
            return
        rng = self.headers.get("Range")
        start = None
        if rng and st.range_support:
            try:
                start = int(rng.split("=", 1)[1].split("-", 1)[0])
            except (IndexError, ValueError):
                start = 0
            if st.range_start_override is not None:
                with st.lock:
                    start = st.range_start_override
                    if st.override_once:
                        st.range_start_override = None
        if start is not None:
            if start >= len(st.payload):
                self._send(416, b"", {"Content-Range": f"bytes */{len(st.payload)}"})
                return
            body = st.payload[start:]
            headers = {} if st.suppress_206_range else {
                "Content-Range": f"bytes {start}-{len(st.payload) - 1}/{len(st.payload)}"}
            self._send(206, body, headers)
            return
        self._send(200, st.payload)


@pytest.fixture()
def httpd():
    state = State()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.state = state
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        yield state, f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


# ------------------------------------------------------------------ helpers
def make_payload(tmp_path: Path, extra: int = 200_000) -> bytes:
    src = tmp_path / "source.gguf"
    write_test_gguf(src)
    return src.read_bytes() + b"\x17" * extra


def call(state: State, url: str, target_name: str = "tiny-Q4_K_M.gguf", *, sha: str | None = "__auto__",
         size: int | None | str = "__auto__", ctx: Ctx | None = None, **extra) -> tuple[dict, Path, Ctx]:
    target = ms.download_target(target_name, None)
    params = {"url": url, "filename": target_name, "name": "Tiny Test"}
    if size == "__auto__":
        params["size_bytes"] = len(state.payload)
    elif size is not None:
        params["size_bytes"] = int(size)
    if sha == "__auto__":
        params["sha256"] = hashlib.sha256(state.payload).hexdigest()
    elif sha is not None:
        params["sha256"] = sha
    params.update(extra)
    ctx = ctx or Ctx()
    return ms._download_to(ctx, params, url, target), target, ctx


def session():
    from nexora_eval.db import session_scope

    return session_scope()


# ------------------------------------------------------------------ 1. normal download
def test_normal_download(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    result, target, ctx = call(state, f"{base}/tiny.gguf")

    assert target.read_bytes() == state.payload
    assert not target.with_suffix(target.suffix + ".part").exists()
    assert result["integrity"] == "sha256" and result["checksum_verified"] is True
    assert result["install_state"] == "installed"
    assert [r["range"] for r in state.requests] == [None]
    assert ctx.diagnostics["http_status"] == 200
    assert ctx.progress == len(state.payload)

    from nexora_eval.orm import LLMModel

    with session() as s:
        m = s.query(LLMModel).one()
        f = m.files[0]
        assert m.runtime == "llamacpp_server"
        assert f.status == "present" and f.sha256 == ctx.diagnostics["calculated_sha256"]
        assert f.provenance["sha256_verified"] is True
        assert f.provenance["http_status"] == 200


# ------------------------------------------------------------------ 2. resumed download
def test_resumed_download_after_dropped_connection(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    state.drop_after = 30_000
    result, target, ctx = call(state, f"{base}/tiny.gguf")

    assert target.read_bytes() == state.payload
    assert result["checksum_verified"] is True
    assert len(state.requests) == 2
    assert state.requests[1]["range"] == "bytes=30000-"
    assert ctx.diagnostics["resume_offset_bytes"] == 30_000


# ------------------------------------------------------------------ 3. Range ignored
def test_server_ignoring_range_restarts_safely(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    state.range_support = False
    target = ms.download_target("tiny-Q4_K_M.gguf", None)
    target.with_suffix(target.suffix + ".part").write_bytes(b"x" * 5_000)

    result, target, ctx = call(state, f"{base}/tiny.gguf")
    assert target.read_bytes() == state.payload
    assert ctx.diagnostics["range_ignored"] is True
    assert result["checksum_verified"] is True


# ------------------------------------------------------------------ 4. 416, partial complete
def test_416_when_partial_is_already_complete(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    target = ms.download_target("tiny-Q4_K_M.gguf", None)
    target.with_suffix(target.suffix + ".part").write_bytes(state.payload)

    result, target, ctx = call(state, f"{base}/tiny.gguf", size=None)
    assert ctx.diagnostics["http_status"] == 416
    assert len(state.requests) == 1 and state.requests[0]["range"] == f"bytes={len(state.payload)}-"
    assert result["checksum_verified"] is True
    assert target.read_bytes() == state.payload


# ------------------------------------------------------------------ 5. 416, invalid partial
def test_416_with_invalid_partial_keeps_file(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    state.force_status = 416
    target = ms.download_target("tiny-Q4_K_M.gguf", None)
    part = target.with_suffix(target.suffix + ".part")
    part.write_bytes(b"y" * 100)

    with pytest.raises(ms.DownloadError) as exc:
        call(state, f"{base}/tiny.gguf")
    assert exc.value.category == "http_416"
    assert part.stat().st_size == 100 and not target.exists()


# ------------------------------------------------------------------ 6. wrong expected size
def test_incorrect_expected_size_fails_clearly(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    with pytest.raises(ms.DownloadError) as exc:
        call(state, f"{base}/tiny.gguf", size=len(state.payload) + 10_000)
    assert exc.value.category == "size_mismatch"
    assert "expected" in str(exc.value)


# ------------------------------------------------------------------ 7. checksum mismatch
def test_checksum_mismatch_is_quarantined(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    bad_sha = "0" * 64
    with pytest.raises(ms.DownloadError) as exc:
        call(state, f"{base}/tiny.gguf", sha=bad_sha)
    assert exc.value.category == "checksum_mismatch"
    target = ms.download_target("tiny-Q4_K_M.gguf", None)
    assert not target.exists()
    q = ms.quarantined_path(target)
    assert q.exists() and q.stat().st_size == len(state.payload)

    from nexora_eval.orm import LLMModel

    with session() as s:
        assert s.query(LLMModel).count() == 0


# ------------------------------------------------------------------ 8. no checksum available
def test_no_checksum_verifies_size_only(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    result, target, ctx = call(state, f"{base}/tiny.gguf", sha=None)
    assert result["checksum_verified"] is False and result["integrity"] == "size_only"
    assert result["expected_sha256"] is None
    assert target.stat().st_size == len(state.payload)
    assert "No authoritative checksum" in ctx.diagnostics["integrity_note"]

    from nexora_eval.orm import LLMModel

    with session() as s:
        assert s.query(LLMModel).one().files[0].provenance["integrity"] == "size_only"


# ------------------------------------------------------------------ 9. interrupted network
def test_interrupted_network_keeps_partial(db_ready, httpd, tmp_path, monkeypatch):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    state.drop_after = 20_000
    monkeypatch.setattr(ms, "MAX_NETWORK_RETRIES", 0)
    target = ms.download_target("tiny-Q4_K_M.gguf", None)
    part = target.with_suffix(target.suffix + ".part")

    with pytest.raises(ms.DownloadError) as exc:
        call(state, f"{base}/tiny.gguf")
    assert exc.value.category == "network"
    assert part.stat().st_size == 20_000 and not target.exists()

    monkeypatch.setattr(ms, "MAX_NETWORK_RETRIES", 8)
    result, target, _ = call(state, f"{base}/tiny.gguf")
    assert result["checksum_verified"] is True and target.read_bytes() == state.payload
    assert state.requests[-1]["range"] == "bytes=20000-"


# ------------------------------------------------------------------ 10. expired signed URL
def test_expired_signed_url_is_refreshed(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    state.redirect_mode = True
    result, target, ctx = call(state, f"{base}/resolve/tiny.gguf")

    assert result["checksum_verified"] is True
    assert state.signed_hits == 2
    assert ctx.diagnostics["expired_link_retries"] == 1
    assert sum(1 for r in state.requests if r["path"].startswith("/resolve")) == 2
    assert "SECRET" not in str(ctx.diagnostics)


# ------------------------------------------------------------------ 11. persistent 403
def test_persistent_403_fails_with_category(db_ready, httpd, tmp_path, monkeypatch):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    state.force_status = 403
    monkeypatch.setattr(ms, "MAX_HTTP_RETRIES", 1)
    with pytest.raises(ms.DownloadError) as exc:
        call(state, f"{base}/tiny.gguf")
    assert exc.value.category == "http_403"
    assert len(state.requests) == 2


# ------------------------------------------------------------------ 12. 404
def test_404_fails_immediately(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    state.force_status = 404
    with pytest.raises(ms.DownloadError) as exc:
        call(state, f"{base}/tiny.gguf")
    assert exc.value.category == "http_404"
    assert len(state.requests) == 1


# ------------------------------------------------------------------ 13. 429 + Retry-After
def test_429_retries_and_honours_retry_after(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    state.status_queue = [429]
    state.retry_after = 0
    result, target, _ = call(state, f"{base}/tiny.gguf")
    assert result["checksum_verified"] is True
    assert len(state.requests) == 2


# ------------------------------------------------------------------ 14. 5xx
def test_5xx_retries_then_succeeds(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    state.status_queue = [500, 502]
    result, target, _ = call(state, f"{base}/tiny.gguf")
    assert result["checksum_verified"] is True
    assert len(state.requests) == 3


def test_persistent_5xx_fails_with_category(db_ready, httpd, tmp_path, monkeypatch):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    state.force_status = 503
    monkeypatch.setattr(ms, "MAX_HTTP_RETRIES", 2)
    with pytest.raises(ms.DownloadError) as exc:
        call(state, f"{base}/tiny.gguf")
    assert exc.value.category == "http_5xx"
    assert len(state.requests) == 3


# ------------------------------------------------------------------ 15. disk space
def test_insufficient_disk_space_refused(client, monkeypatch):
    class Usage:
        free = 1024

    monkeypatch.setattr(ms.shutil, "disk_usage", lambda *_a, **_k: Usage())
    r = client.post("/api/models/download", json={
        "url": "https://example.com/space-Q4_K_M.gguf",
        "filename": "space-Q4_K_M.gguf",
        "size_bytes": 100 * 1024 * 1024,
    })
    assert r.status_code == 400
    assert "disk space" in r.json()["detail"].lower()


# ------------------------------------------------------------------ 16. Windows file lock
def test_windows_file_lock_retried(db_ready, httpd, tmp_path, monkeypatch):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    target = ms.download_target("tiny-Q4_K_M.gguf", None)
    real_replace = os.replace
    calls = {"n": 0}

    def flaky(src, dst):
        if Path(dst) == target and calls["n"] < 2:
            calls["n"] += 1
            raise PermissionError("locked by antivirus")
        return real_replace(src, dst)

    monkeypatch.setattr(ms.os, "replace", flaky)
    result, target, _ = call(state, f"{base}/tiny.gguf")
    assert result["install_state"] == "installed"
    assert calls["n"] == 2 and target.exists()


def test_windows_file_lock_persistent_keeps_verified_partial(db_ready, httpd, tmp_path, monkeypatch):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    target = ms.download_target("tiny-Q4_K_M.gguf", None)

    def locked(_src, dst):
        if Path(dst) == target:
            raise PermissionError("always locked")
        raise AssertionError("unexpected replace")

    monkeypatch.setattr(ms.os, "replace", locked)
    with pytest.raises(ms.DownloadError) as exc:
        call(state, f"{base}/tiny.gguf")
    assert exc.value.category == "file_lock"
    part = target.with_suffix(target.suffix + ".part")
    assert part.exists() and part.stat().st_size == len(state.payload)
    assert not target.exists()


# ------------------------------------------------------------------ 17. DB write failure
def test_db_failure_then_reconcile_recovers_file(db_ready, httpd, tmp_path, monkeypatch):
    state, base = httpd
    state.payload = make_payload(tmp_path)

    def broken(*_a, **_k):
        raise RuntimeError("database is locked")

    real_register = ms.register_gguf
    monkeypatch.setattr(ms, "register_gguf", broken)
    with pytest.raises(ms.DownloadError) as exc:
        call(state, f"{base}/tiny.gguf")
    assert exc.value.category == "db_error"
    target = ms.download_target("tiny-Q4_K_M.gguf", None)
    assert target.exists() and target.read_bytes() == state.payload

    monkeypatch.setattr(ms, "register_gguf", real_register)
    rec = ms.reconcile_managed_models()
    assert rec["recovered"] >= 1

    from nexora_eval.orm import LLMModel

    with session() as s:
        m = s.query(LLMModel).one()
        f = m.files[0]
        assert f.status == "present" and f.provenance["recovered_from_disk"] is True
        assert f.provenance["integrity"] == "not_verified"


# ------------------------------------------------------------------ 18. restart recovery
def test_restart_requeues_resumable_and_interrupts_others(db_ready):
    from nexora_eval.jobs import recover_interrupted_jobs
    from nexora_eval.orm import Job

    with session() as s:
        a = Job(kind="models.download", status="running", resumable=True, params={})
        b = Job(kind="models.download", status="running", resumable=False, params={})
        c = Job(kind="models.download", status="running", resumable=True, params={}, cancel_requested=True)
        s.add_all([a, b, c])
        s.flush()
        ids = (a.id, b.id, c.id)
    rec = recover_interrupted_jobs()
    assert rec == {"requeued": 1, "interrupted": 2}
    with session() as s:
        assert s.get(Job, ids[0]).status == "queued"
        assert s.get(Job, ids[1]).status == "interrupted"
        assert s.get(Job, ids[2]).status == "interrupted"


# ------------------------------------------------------------------ 19. restart after move
def test_restart_after_download_before_metadata(db_ready, client):
    from nexora_eval.config import get_settings

    orphan = get_settings().resolved_models_dir() / "orphan" / "recovered-Q4_K_M.gguf"
    orphan.parent.mkdir(parents=True, exist_ok=True)
    write_test_gguf(orphan)

    assert ms.reconcile_managed_models()["recovered"] == 1
    assert ms.reconcile_managed_models()["recovered"] == 0  # idempotent

    models = client.get("/api/models").json()
    assert len(models) == 1
    m = models[0]
    assert m["installation_state"] == "integrity_warning"
    assert m["files"][0]["integrity"] == "not_verified"
    assert m["files"][0]["status"] == "present"


# ------------------------------------------------------------------ 20. complete partial
def test_valid_complete_partial_installs_without_network(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    target = ms.download_target("tiny-Q4_K_M.gguf", None)
    target.with_suffix(target.suffix + ".part").write_bytes(state.payload)

    result, target, _ = call(state, f"{base}/tiny.gguf")
    assert state.requests == []
    assert result["checksum_verified"] is True and target.exists()


# ------------------------------------------------------------------ 21. duplicates
def test_duplicate_download_is_refused(client):
    from nexora_eval.orm import Job

    url = "https://example.com/dup-Q4_K_M.gguf"
    with session() as s:
        s.add(Job(kind="models.download", status="running", resumable=True,
                  params={"url": url, "filename": "dup-Q4_K_M.gguf"}))
    r = client.post("/api/models/download", json={"url": url, "filename": "dup-Q4_K_M.gguf"})
    assert r.status_code == 400
    assert "already downloading" in r.json()["detail"].lower()


def test_active_download_lock_refuses_second_writer(db_ready, httpd, tmp_path):
    from nexora_eval.jobs import JobContext

    state, base = httpd
    state.payload = make_payload(tmp_path)
    params = {"url": f"{base}/tiny.gguf", "filename": "tiny-Q4_K_M.gguf", "size_bytes": len(state.payload)}
    key = ms.download_key(params)
    with ms._ACTIVE_LOCK:
        ms._ACTIVE_DOWNLOADS.add(key)
    try:
        with pytest.raises(ms.DownloadError) as exc:
            ms._job_download(JobContext(job_id="job_test", params=params))
        assert exc.value.category == "duplicate"
        assert state.requests == []
    finally:
        with ms._ACTIVE_LOCK:
            ms._ACTIVE_DOWNLOADS.discard(key)


# ------------------------------------------------------------------ 22. runtime discovery
def test_installed_model_is_discoverable_for_runtime(db_ready, httpd, tmp_path):
    from nexora_eval.api.models import _model_out
    from nexora_eval.modellab.gguf import read_gguf
    from nexora_eval.orm import LLMModel

    state, base = httpd
    state.payload = make_payload(tmp_path)
    result, target, _ = call(state, f"{base}/tiny.gguf")

    with session() as s:
        m = s.get(LLMModel, result["model_id"])
        assert m.runtime == "llamacpp_server"
        f = ms.model_file(m)
        assert f is not None and Path(f.path).exists()
        assert read_gguf(f.path, read_tensors=False)["architecture"] == "llama"
        out = _model_out(m)
        assert out["installation_state"] == "installed"
        assert out["files"][0]["integrity"] == "sha256_verified"


# ------------------------------------------------------------------ Range edge cases
def test_206_without_content_range_is_rejected(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    state.suppress_206_range = True
    target = ms.download_target("tiny-Q4_K_M.gguf", None)
    target.with_suffix(target.suffix + ".part").write_bytes(b"z" * 1_000)

    with pytest.raises(ms.DownloadError) as exc:
        call(state, f"{base}/tiny.gguf")
    assert exc.value.category == "range_mismatch"
    assert not target.exists()


def test_wrong_resume_offset_discards_partial(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = make_payload(tmp_path)
    target = ms.download_target("tiny-Q4_K_M.gguf", None)
    target.with_suffix(target.suffix + ".part").write_bytes(b"j" * 1_000)
    state.range_start_override = 500
    state.override_once = True

    result, target, _ = call(state, f"{base}/tiny.gguf")
    assert result["checksum_verified"] is True
    assert target.read_bytes() == state.payload
    assert len(state.requests) == 2


def test_invalid_gguf_is_kept_but_not_installed(db_ready, httpd, tmp_path):
    state, base = httpd
    state.payload = b"NOT-A-GGUF-FILE" + b"\x00" * 500
    with pytest.raises(ms.DownloadError) as exc:
        call(state, f"{base}/tiny.gguf")
    assert exc.value.category == "invalid_gguf"
    target = ms.download_target("tiny-Q4_K_M.gguf", None)
    assert not target.exists()
    assert target.with_suffix(target.suffix + ".invalid").exists()


# ------------------------------------------------------------------ checksum source rules
def test_hf_lfs_sha256_rules():
    from nexora_eval.modellab.hf import lfs_sha256

    good = "A" * 64
    assert lfs_sha256({"sha256": good}) == good.lower()
    assert lfs_sha256({"oid": good}) is None          # Xet oid is not a SHA-256
    assert lfs_sha256({"sha256": "not-a-digest"}) is None
    assert lfs_sha256(None) is None
    assert lfs_sha256({}) is None


def test_cross_host_redirect_does_not_leak_authorization():
    """httpx strips Authorization when a redirect changes host (used by the HF CDN)."""
    import httpx

    seen = {}

    class Target(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *_a):
            pass

        def do_GET(self):  # noqa: N802
            seen["auth"] = self.headers.get("Authorization")
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

    class Redirect(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *_a):
            pass

        def do_GET(self):  # noqa: N802
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{target.server_address[1]}/file")
            self.send_header("Content-Length", "0")
            self.end_headers()

    target = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Target)
    redirect = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Redirect)
    for srv in (target, redirect):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        r = httpx.get(f"http://127.0.0.1:{redirect.server_address[1]}/start",
                      headers={"Authorization": "Bearer secret-token"}, follow_redirects=True)
        assert r.status_code == 200
        assert seen["auth"] is None
    finally:
        for srv in (target, redirect):
            srv.shutdown()
            srv.server_close()


# ------------------------------------------------------------------ diagnostics
def test_diagnostics_report_redacts_signed_url():
    from nexora_eval.orm import Job

    job = Job(
        id="job_test", kind="models.download", status="failed",
        params={"url": "https://cdn.example.com/a.gguf?X-Amz-Signature=SECRET&token=TOKEN",
                "filename": "a.gguf", "size_bytes": 10, "sha256": "a" * 64},
        result={"diagnostics": {"http_status": 403, "expected_size_bytes": 10, "downloaded_bytes": 3,
                                "error_category": "http_403", "error_message": "denied"}},
        error="HTTP 403 denied",
    )
    text = ms.format_download_diagnostics(job)
    assert "SECRET" not in text and "TOKEN" not in text and "X-Amz" not in text
    assert "https://cdn.example.com/a.gguf" in text
    for label in ("Expected size", "Checksum type", "Resume offset", "Installation state",
                  "Error category", "Expected SHA-256"):
        assert label in text
