"""Phase 4 regression tests for the HTTP security boundary (CSRF, host guard, headers, CORS)."""
from __future__ import annotations


def test_state_changing_api_requires_client_header(client):
    body = {"name": "CSRF probe", "kind": "general"}
    assert client.post("/api/workspaces", json=body, headers={"X-Eval-Client": ""}).status_code == 403
    # The pre-rename header is still accepted for cached bundles.
    ok = client.post("/api/workspaces", json=body, headers={"X-Eval-Client": "", "X-Nexora-Client": "1"})
    assert ok.status_code == 200, ok.text
    # Reads do not need the header.
    assert client.get("/api/workspaces", headers={"X-Eval-Client": ""}).status_code == 200


def test_dns_rebinding_host_guard(client):
    assert client.get("/api/settings", headers={"Host": "attacker.example"}).status_code == 403
    assert client.get("/api/settings", headers={"Host": "127.0.0.1:8000"}).status_code == 200


def test_security_headers_are_present(client):
    h = client.get("/api/settings").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "SAMEORIGIN"
    assert h["referrer-policy"] == "no-referrer"
    csp = h["content-security-policy"]
    assert "default-src 'self'" in csp and "object-src 'none'" in csp and "frame-ancestors" in csp
    assert "camera=()" in h["permissions-policy"]


def test_no_cors_headers_for_foreign_origins(client):
    r = client.options("/api/settings", headers={
        "Origin": "https://attacker.example",
        "Access-Control-Request-Method": "GET",
    })
    assert "access-control-allow-origin" not in r.headers
    assert "access-control-allow-credentials" not in r.headers
