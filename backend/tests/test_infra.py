"""Security, migrations, model registry, downloads (local HTTP server) and HF adapter (mocked)."""
from __future__ import annotations

import hashlib
import http.server
import json
import logging
import threading
import time
from pathlib import Path

import httpx
import pytest

from nexora_eval.modellab.gguf import write_test_gguf


# ------------------------------------------------------------------ security
def test_security_headers_and_guards(client):
    from fastapi.testclient import TestClient

    raw = TestClient(client.app)
    assert raw.post("/api/benchmarks", json={"name": "x"}).status_code == 403  # CSRF header missing
    assert client.get("/api/system/status", headers={"host": "attacker.example"}).status_code == 403  # DNS rebinding
    r = client.get("/api/system/status")
    assert r.headers["x-frame-options"] == "SAMEORIGIN"
    assert client.put("/api/settings", json={"host": "0.0.0.0"}).status_code == 400
    assert client.get("/api/settings").json()["host"] == "127.0.0.1"


def test_secrets_never_returned_or_logged(client, caplog, data_dir):
    caplog.set_level(logging.INFO)
    client.put("/api/secrets/huggingface_token", json={"value": "hf_abcdefghijklmnop"})
    assert client.get("/api/secrets/huggingface_token").json() == {"ref": "huggingface_token", "configured": True,
                                                                  "store": client.get("/api/secrets/huggingface_token").json()["store"]}
    logging.getLogger("x").info("token is Bearer hf_abcdefghijklmnop")
    log_text = (data_dir / "logs" / "app.log").read_text()
    assert "hf_abcdefghijklmnop" not in log_text and "hf_abcdefghijklmnop" not in caplog.text
    from nexora_eval.db import db_path

    assert b"hf_abcdefghijklmnop" not in db_path().read_bytes()
    client.put("/api/settings", json={"ocr_enabled": True})
    assert b"hf_abcdefghijklmnop" not in (data_dir / "settings.json").read_bytes()


def test_path_validation(client, tmp_path):
    assert client.post("/api/documents/scan", json={"root": "relative/path"}).status_code == 400
    assert client.post("/api/documents/scan", json={"root": str(tmp_path / "nope")}).status_code == 400
    assert client.post("/api/models/import", json={"path": str(tmp_path / "missing.gguf")}).status_code == 400
    assert client.post("/api/models/download", json={"url": "file:///etc/passwd"}).status_code == 400
    assert client.post("/api/models/download", json={"url": "https://example.com/setup.py"}).status_code == 400
    assert client.put("/api/settings", json={"llama_server_path": str(tmp_path / "nope.exe")}).status_code == 400


def test_scanner_skips_app_directory(db_ready, tmp_path, monkeypatch):
    from nexora_eval.config import PROJECT_MARKER
    from nexora_eval.documents.service import iter_candidate_files

    (tmp_path / "lib" / "app").mkdir(parents=True)
    (tmp_path / "lib" / "app" / PROJECT_MARKER).touch()
    (tmp_path / "lib" / "app" / "inside.txt").write_text("x")
    (tmp_path / "lib" / "a.txt").write_text("y")
    (tmp_path / "lib" / "virus.exe").write_text("z")
    names = [p.name for p in iter_candidate_files(tmp_path / "lib")]
    assert names == ["a.txt"]


# ------------------------------------------------------------------ migrations / backup
def test_migrations_idempotent_and_backup(db_ready):
    from nexora_eval import db

    v = db.current_schema_version()
    assert v == db.MIGRATIONS[-1][0]
    assert db.migrate() == v
    ran = []
    db.MIGRATIONS.append((v + 1, "test migration", lambda conn: ran.append(1)))
    try:
        assert db.migrate() == v + 1 and ran == [1]
        assert list((db_ready / "backups").glob(f"nexora_eval-v{v}-*.sqlite3"))
    finally:
        db.MIGRATIONS.pop()
    assert db.backup_database().exists()


# ------------------------------------------------------------------ model registry
def test_import_local_gguf_and_unsupported(client, tmp_path):
    p = tmp_path / "phi-mini-Q4_K_M.gguf"
    write_test_gguf(p)
    m = client.post("/api/models/import", json={"path": str(p)}).json()
    assert m["quantization"] == "Q4_K_M" and m["architecture"] == "llama" and m["verification_status"] == "metadata_ok"
    assert m["files"][0]["managed"] is False and m["files"][0]["sha256"] == hashlib.sha256(p.read_bytes()).hexdigest()
    assert m["compatibility"]["verdict"] in ("likely_ok", "probably_ok", "tight", "insufficient_ram")
    st = tmp_path / "model.safetensors"
    st.write_bytes(b"x")
    m2 = client.post("/api/models/import", json={"path": str(st)}).json()
    assert m2["verification_status"] == "unsupported_format"
    # loading without llama-server configured fails clearly, never claims success
    r = client.post(f"/api/models/{m['id']}/test", json={}).json()
    assert r["ok"] is False and "llama-server" in r["error"]
    d = client.post(f"/api/models/{m['id']}/delete", json={"delete_file": True}).json()
    assert d["deleted"] and p.exists()  # unmanaged files are never deleted


# ------------------------------------------------------------------ downloads with Range/resume
class RangeHandler(http.server.BaseHTTPRequestHandler):
    payload = b""
    fail_after: int | None = None

    def log_message(self, *a):
        pass

    def do_GET(self):
        data = self.payload
        start = 0
        rng = self.headers.get("Range")
        if rng:
            start = int(rng.split("=")[1].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        else:
            self.send_response(200)
        body = data[start:]
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if RangeHandler.fail_after is not None and not rng:
            self.wfile.write(body[: RangeHandler.fail_after])
            self.wfile.flush()
            return
        self.wfile.write(body)


@pytest.fixture()
def http_server(tmp_path):
    src = tmp_path / "srv.gguf"
    write_test_gguf(src)
    RangeHandler.payload = src.read_bytes() + b"\0" * 300_000
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv
    srv.shutdown()


def _wait(client, jid):
    for _ in range(300):
        j = client.get(f"/api/jobs/{jid}").json()
        if j["status"] not in ("queued", "running"):
            return j
        time.sleep(0.05)
    raise TimeoutError


def test_download_resume_and_checksum(client, http_server, monkeypatch):
    from nexora_eval.modellab import service as ms

    url = f"http://127.0.0.1:{http_server.server_port}/models/tiny-Q4_K_M.gguf"
    data = RangeHandler.payload
    sha = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(ms.time, "sleep", lambda s: None)  # no back-off waits in tests
    # server drops the first connection mid-file -> the job resumes with a Range request by itself
    RangeHandler.fail_after = 100_000
    j = _wait(client, client.post("/api/models/download", json={"url": url, "size_bytes": len(data), "sha256": sha}).json()["job_id"])
    RangeHandler.fail_after = None
    assert j["status"] == "completed", j
    assert j["result"]["checksum_verified"] is True
    m = client.get(f"/api/models/{j['result']['model_id']}").json()
    assert m["files"][0]["managed"] and m["files"][0]["sha256"] == sha and m["quantization"] == "Q4_K_M"
    # checksum mismatch is quarantined
    j3 = _wait(client, client.post("/api/models/download", json={"url": url.replace("tiny", "other"), "sha256": "0" * 64}).json()["job_id"])
    assert j3["status"] == "failed" and "SHA-256" in j3["error"]


def test_download_duplicates_refused_and_oversized_part_discarded(client, http_server, data_dir):
    from nexora_eval import jobs
    from nexora_eval.modellab import service as ms

    url = f"http://127.0.0.1:{http_server.server_port}/m/dup-Q4_K_M.gguf"
    params = {"url": url, "size_bytes": len(RangeHandler.payload)}
    # an active job for the same file makes a second request fail with 400
    from nexora_eval.db import session_scope
    from nexora_eval.orm import Job

    with session_scope() as s:
        s.add(Job(id="job_fake_active", kind="models.download", status="running", params=params))
    assert client.post("/api/models/download", json=params).status_code == 400
    with session_scope() as s:
        s.get(Job, "job_fake_active").status = "cancelled"
    # the in-process lock stops two handlers writing one file even if both were queued
    key = ms.download_key(params)
    ms._ACTIVE_DOWNLOADS.add(key)
    try:
        jid = jobs.submit("models.download", params)
        j = _wait(client, jid)
        assert j["status"] == "failed" and "already running" in j["error"]
    finally:
        ms._ACTIVE_DOWNLOADS.discard(key)
    # a partial file larger than the real file (corrupted) is discarded and the download starts over
    target = ms.download_target("dup-Q4_K_M.gguf", None)
    target.with_suffix(target.suffix + ".part").write_bytes(b"x" * (len(RangeHandler.payload) + 50))
    j = _wait(client, client.post("/api/models/download", json=params).json()["job_id"])
    assert j["status"] == "completed", j
    assert target.read_bytes() == RangeHandler.payload


# ------------------------------------------------------------------ Hugging Face adapter (mocked API)
def test_hf_adapter_parsing():
    from nexora_eval.modellab import hf

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/models":
            assert req.url.params["filter"] == "gguf"
            return httpx.Response(200, json=[{"id": "org/Tiny-GGUF", "downloads": 10, "tags": ["gguf", "license:apache-2.0"]}])
        if req.url.path == "/api/models/org/Tiny-GGUF":
            return httpx.Response(200, json={"sha": "abc", "cardData": {"license": "apache-2.0"}, "tags": [], "gguf": {"architecture": "qwen2", "context_length": 32768, "total": 494000000},
                                             "siblings": [{"rfilename": "tiny-q4_k_m.gguf", "size": 400_000_000, "lfs": {"sha256": "f" * 64}},
                                                          {"rfilename": "model.safetensors", "size": 1_000_000_000},
                                                          {"rfilename": "setup.py", "size": 100}, {"rfilename": "README.md", "size": 5}]})
        return httpx.Response(404)

    t = httpx.MockTransport(handler)
    res = hf.search_models("tiny", transport=t)
    assert res[0]["repo_id"] == "org/Tiny-GGUF" and res[0]["licence"] == "apache-2.0" and res[0]["status"] == "discoverable"
    d = hf.model_details("org/Tiny-GGUF", transport=t)
    names = [f["filename"] for f in d["files"]]
    assert names == ["tiny-q4_k_m.gguf", "model.safetensors"]  # scripts/readme never offered
    assert d["files"][0]["quantization"] == "Q4_K_M" and d["files"][0]["sha256"] == "f" * 64
    assert d["files"][1]["support"] == "unsupported_format" and d["parameter_count"] == 494000000
    assert "/resolve/abc/" in d["files"][0]["download_url"]
    with pytest.raises(ValueError):
        hf.model_details("../../etc", transport=t)


# ------------------------------------------------------------------ openai-compatible adapter (mocked SSE)
def test_openai_compat_streaming_and_errors(monkeypatch):
    from nexora_eval.config import GenerationDefaults
    from nexora_eval.providers.base import ProviderError
    from nexora_eval.providers.openai_compat import OpenAICompatProvider

    sse = "".join(f"data: {json.dumps(e)}\n\n" for e in [
        {"choices": [{"delta": {"content": "Hel"}}]}, {"choices": [{"delta": {"content": "lo"}, "finish_reason": "stop"}]},
        {"choices": [], "usage": {"completion_tokens": 2, "prompt_tokens": 5}}]) + "data: [DONE]\n\n"

    def handler(req):
        body = json.loads(req.content)
        if body["model"] == "bad":
            return httpx.Response(401, text="invalid key sk-zzzzzzzzzzzz")
        assert req.headers["authorization"] == "Bearer sk-test-key-123"
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

    real = httpx.Client

    def fake_client(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real(*a, **kw)

    monkeypatch.setattr(httpx, "Client", fake_client)
    p = OpenAICompatProvider("t", "https://x/v1", "good", api_key="sk-test-key-123")
    r = p.chat([{"role": "user", "content": "hi"}], GenerationDefaults())
    assert r.text == "Hello" and r.completion_tokens == 2 and r.ttft_ms is not None and r.finish_reason == "stop"
    with pytest.raises(ProviderError) as e:
        OpenAICompatProvider("t", "https://x/v1", "bad", api_key="sk-zzzzzzzzzzzz", max_retries=0).chat([{"role": "user", "content": "x"}], GenerationDefaults())
    assert "sk-zzzzzzzzzzzz" not in str(e.value)


def test_adb_result_normalisation_never_invents():
    from nexora_eval.devices.adb import REMOTE_PATH_RE, normalise_result

    n = normalise_result({"load_time_ms": 1200, "tokens_per_s": "fast", "model_name": "x"})
    assert n["load_time_ms"]["available"] and not n["tokens_per_s"]["available"] and n["peak_memory_mb"]["value"] is None
    assert REMOTE_PATH_RE.match("/sdcard/Android/data/com.nexora.app/files/bench/result.json")
    assert not REMOTE_PATH_RE.match("/data/data/com.x/secret.json")
    from nexora_eval.devices.adb import AdbError, pull_result_file

    with pytest.raises(AdbError):
        pull_result_file("emulator-5554", "/sdcard/Android/data/com.x/files/../../../x.json")
