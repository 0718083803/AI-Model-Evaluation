"""Phase 4 regression tests: document scan roots, traversal, symlinks and file serving."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_platform import wait_job  # noqa: E402


def permit(client, folder: Path) -> list[str]:
    r = client.post("/api/documents/roots", json={"root": str(folder)})
    assert r.status_code == 200, r.text
    return r.json()["roots"]


def make_doc_folder(root: Path, name="notes.txt", text="Cell membrane note") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")
    return root


def scan(client, folder: Path):
    return client.post("/api/documents/scan", json={"root": str(folder)})


def test_scan_requires_an_explicitly_permitted_root(client, tmp_path):
    folder = make_doc_folder(tmp_path / "materials")

    denied = scan(client, folder)
    assert denied.status_code == 400
    assert "permitted" in denied.json()["detail"]

    roots = permit(client, folder)
    assert str(folder.resolve()) in roots
    assert client.get("/api/documents").json() == []

    accepted = scan(client, folder)
    assert accepted.status_code == 200, accepted.text
    assert wait_job(client, accepted.json()["job_id"])["status"] == "completed"
    docs = client.get("/api/documents").json()
    assert [d["filename"] for d in docs] == ["notes.txt"]
    assert Path(docs[0]["path"]).resolve() == (folder / "notes.txt").resolve()


def test_scan_rejects_relative_traversal_missing_and_app_folder(client, tmp_path):
    allowed = make_doc_folder(tmp_path / "allowed")
    outside = make_doc_folder(tmp_path / "outside", "secret.txt")
    permit(client, allowed)

    relative = scan(client, Path("relative/folder"))
    assert relative.status_code == 400 and "absolute" in relative.json()["detail"]

    traversal = scan(client, allowed / ".." / "outside")
    assert traversal.status_code == 400
    assert "permitted" in traversal.json()["detail"]

    missing = scan(client, tmp_path / "does-not-exist")
    assert missing.status_code == 400
    assert "Cannot access" in missing.json()["detail"]

    from eval_lab.config import PROJECT_ROOT
    app = scan(client, PROJECT_ROOT)
    assert app.status_code == 400
    assert "application" in app.json()["detail"].lower()
    assert (outside / "secret.txt").exists()


def _link_dir(target: Path, link: Path) -> bool:
    """Create a directory symlink, falling back to a Windows junction (no admin needed)."""
    try:
        os.symlink(target, link, target_is_directory=True)
        return True
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        import subprocess
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        return r.returncode == 0
    return False


def test_scan_does_not_catalogue_links_that_leave_the_root(client, tmp_path):
    allowed = make_doc_folder(tmp_path / "allowed")
    outside = make_doc_folder(tmp_path / "outside", "outside.txt", "must not be catalogued")
    if not _link_dir(outside, allowed / "linked_dir"):
        pytest.skip("link creation is not permitted on this system")
    file_link = allowed / "linked.txt"
    try:
        os.symlink(outside / "outside.txt", file_link)
    except (OSError, NotImplementedError):
        file_link = None
    permit(client, allowed)

    job = scan(client, allowed)
    assert job.status_code == 200
    assert wait_job(client, job.json()["job_id"])["status"] == "completed"
    docs = client.get("/api/documents").json()
    names = {d["filename"] for d in docs}
    assert names == {"notes.txt"}
    assert all("outside" not in d["path"] for d in docs)

    # A linked scan root resolves to its target, which is not a permitted root.
    escaped = scan(client, allowed / "linked_dir")
    assert escaped.status_code == 400
    assert "permitted" in escaped.json()["detail"]


def test_document_file_serving_refuses_paths_outside_the_scanned_folder(client, tmp_path):
    folder = make_doc_folder(tmp_path / "materials")
    permit(client, folder)
    job = scan(client, folder)
    assert job.status_code == 200
    assert wait_job(client, job.json()["job_id"])["status"] == "completed"
    doc = client.get("/api/documents").json()[0]

    assert client.get(f"/api/documents/{doc['id']}/file").status_code == 200

    secret = tmp_path / "secret.txt"
    secret.write_text("secret", encoding="utf-8")
    from eval_lab.db import session_scope
    from eval_lab.orm import Document

    with session_scope() as s:
        d = s.get(Document, doc["id"])
        d.path = str(secret)
    assert client.get(f"/api/documents/{doc['id']}/file").status_code == 404


def test_settings_reject_invalid_document_roots(client, tmp_path):
    good = make_doc_folder(tmp_path / "good")
    assert client.put("/api/settings", json={"document_roots": ["relative/path"]}).status_code == 400
    assert client.put("/api/settings", json={"document_roots": [str(tmp_path / "missing")]}).status_code == 400
    from eval_lab.config import PROJECT_ROOT
    assert client.put("/api/settings", json={"document_roots": [str(PROJECT_ROOT)]}).status_code == 400

    ok = client.put("/api/settings", json={"document_roots": [str(good) + os.sep + ".." + os.sep + "good"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["document_roots"] == [str(good.resolve())]


def test_removing_a_root_keeps_catalogued_documents(client, tmp_path):
    folder = make_doc_folder(tmp_path / "materials")
    permit(client, folder)
    job = scan(client, folder)
    assert job.status_code == 200
    assert wait_job(client, job.json()["job_id"])["status"] == "completed"
    assert len(client.get("/api/documents").json()) == 1

    removed = client.delete("/api/documents/roots", params={"root": str(folder)})
    assert removed.status_code == 200
    assert removed.json()["roots"] == []
    assert len(client.get("/api/documents").json()) == 1
    assert scan(client, folder).status_code == 400
