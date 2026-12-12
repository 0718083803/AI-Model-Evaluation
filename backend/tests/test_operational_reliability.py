"""Phase 4 checks for health reporting and database backup integrity."""
from __future__ import annotations

import sqlite3


def test_health_endpoint_reports_schema(client):
    r = client.get("/api/health")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["schema_version"] >= 5
    assert body["version"]


def test_manual_backup_is_a_consistent_database(client):
    created = client.post("/api/system/backup")
    assert created.status_code == 200, created.text
    path = created.json()["path"]
    con = sqlite3.connect(path)
    try:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert con.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] >= 5
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"experiments", "models", "documents", "workspaces"} <= tables
    finally:
        con.close()
