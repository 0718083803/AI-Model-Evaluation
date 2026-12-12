"""Phase 4 regression tests: workspace isolation of experiments, responses, exports and benchmarks."""
from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).parent))
from test_acceptance import make_model, make_smoke  # noqa: E402
from test_platform import default_ws, import_csv, make_mock_model, run_generic_experiment  # noqa: E402

CSV_TEXT = ("id,question,answer,category,difficulty\n"
            "1,What is 2+2?,4,arithmetic,easy\n"
            "2,Capital of Zimbabwe?,Harare,geography,easy\n")


def new_ws(client, name):
    r = client.post("/api/workspaces", json={"name": name, "kind": "general"})
    assert r.status_code == 200, r.text
    return r.json()


def dataset_experiment(client, ws_id, name="Isolated run"):
    imported = import_csv(client, ws_id, CSV_TEXT, name=f"DS {name}")
    frozen = client.post(f"/api/dataset-versions/{imported['version_id']}/freeze?workspace_id={ws_id}")
    assert frozen.status_code == 200, frozen.text
    return run_generic_experiment(client, ws_id, imported["version_id"], make_mock_model(name=f"Model {name}"))


def test_experiment_reads_require_owning_workspace(client):
    a = new_ws(client, "Alpha isolation")
    b = new_ws(client, "Beta isolation")
    exp_id = dataset_experiment(client, a["id"])

    assert client.get(f"/api/experiments/{exp_id}?workspace_id={a['id']}").status_code == 200
    assert client.get(f"/api/experiments/{exp_id}/responses?workspace_id={a['id']}").status_code == 200

    denied = [
        f"/api/experiments/{exp_id}",
        f"/api/experiments/{exp_id}?workspace_id={b['id']}",
        f"/api/experiments/{exp_id}/responses",
        f"/api/experiments/{exp_id}/responses?workspace_id={b['id']}",
        f"/api/experiments/{exp_id}/comparison?workspace_id={b['id']}",
        f"/api/experiments/{exp_id}/export.csv?workspace_id={b['id']}",
        f"/api/experiments/{exp_id}/export.json",
        "/api/experiments/exp_missing?workspace_id=" + a["id"],
    ]
    for url in denied:
        r = client.get(url)
        assert r.status_code == 404, (url, r.status_code, r.text)
        assert exp_id not in r.text

    ok = client.get(f"/api/experiments/{exp_id}/export.csv?workspace_id={a['id']}")
    assert ok.status_code == 200 and len(ok.content) > 0

    listings_b = client.get(f"/api/experiments?workspace_id={b['id']}").json()
    assert all(e["id"] != exp_id for e in listings_b)
    listings_a = client.get(f"/api/experiments?workspace_id={a['id']}").json()
    assert any(e["id"] == exp_id for e in listings_a)


def test_experiment_mutations_require_owning_workspace(client):
    a = new_ws(client, "Alpha mutate")
    b = new_ws(client, "Beta mutate")
    exp_id = dataset_experiment(client, a["id"])

    for url, body in (
        (f"/api/experiments/{exp_id}/start?workspace_id={b['id']}", None),
        (f"/api/experiments/{exp_id}/start", None),
        (f"/api/experiments/{exp_id}/cancel?workspace_id={b['id']}", None),
        (f"/api/experiments/{exp_id}/rejudge?workspace_id={b['id']}", {"outcomes": []}),
        (f"/api/experiments/{exp_id}/duplicate?workspace_id={b['id']}", {"name": "stolen copy"}),
    ):
        r = client.post(url, json=body) if body is not None else client.post(url)
        assert r.status_code == 404, (url, r.status_code, r.text)

    # The cross-workspace attempts must not have queued work or created a copy.
    summary = client.get(f"/api/experiments/{exp_id}?workspace_id={a['id']}").json()
    assert summary["experiment"]["status"] == "completed"
    copies = [e for e in client.get(f"/api/experiments?workspace_id={b['id']}").json()
              if e["name"] == "stolen copy"]
    assert copies == []


def test_response_records_require_owning_workspace(client):
    a = new_ws(client, "Alpha responses")
    b = new_ws(client, "Beta responses")
    exp_id = dataset_experiment(client, a["id"])
    rows = client.get(f"/api/experiments/{exp_id}/responses?workspace_id={a['id']}").json()
    rid = rows[0]["response_id"]

    assert client.get(f"/api/responses/{rid}?workspace_id={a['id']}").status_code == 200
    assert client.get(f"/api/responses/{rid}?workspace_id={b['id']}").status_code == 404
    assert client.get(f"/api/responses/{rid}").status_code == 404
    assert client.post(f"/api/responses/{rid}/review?workspace_id={b['id']}",
                       json={"status": "accepted"}).status_code == 404
    assert client.post(f"/api/responses/{rid}/human-mark?workspace_id={b['id']}",
                       json={"score": 1.0}).status_code == 404
    assert client.post(f"/api/responses/{rid}/human-mark",
                       json={"score": 1.0}).status_code == 404

    before = client.get(f"/api/responses/{rid}?workspace_id={a['id']}").json()["response"]
    assert before["review_status"] == "pending"

    accepted = client.post(f"/api/responses/{rid}/review?workspace_id={a['id']}",
                           json={"status": "accepted"})
    assert accepted.status_code == 200
    marked = client.post(f"/api/responses/{rid}/human-mark?workspace_id={a['id']}",
                         json={"score": 1.0, "comment": "checked"})
    assert marked.status_code == 200

    assert client.get(f"/api/compare?experiment_ids={exp_id}&workspace_id={b['id']}").status_code == 404


def test_benchmark_suite_and_version_require_owning_workspace(client):
    a = new_ws(client, "Alpha benchmarks")
    b = new_ws(client, "Beta benchmarks")
    created = client.post("/api/benchmarks", json={
        "name": "Alpha benchmark", "description": "isolated", "purpose": "formal",
        "category": "mixed", "workspace_id": a["id"]})
    assert created.status_code == 200, created.text
    suite = created.json()
    vid = suite["versions"][0]["id"]

    assert client.get(f"/api/benchmarks/versions/{vid}?workspace_id={a['id']}").status_code == 200
    assert client.get(f"/api/benchmarks/versions/{vid}?workspace_id={b['id']}").status_code == 404
    assert client.get(f"/api/benchmarks/versions/{vid}").status_code == 404
    assert client.post(f"/api/benchmarks/versions/{vid}/publish?workspace_id={b['id']}").status_code == 404
    assert client.post(f"/api/benchmarks/{suite['id']}/versions?workspace_id={b['id']}",
                       json={"copy_from": vid}).status_code == 404

    names_b = [s["name"] for s in client.get(f"/api/benchmarks?workspace_id={b['id']}").json()]
    names_a = [s["name"] for s in client.get(f"/api/benchmarks?workspace_id={a['id']}").json()]
    assert "Alpha benchmark" not in names_b and "Alpha benchmark" in names_a


def test_benchmark_experiment_cannot_borrow_another_workspaces_version(client, tmp_path):
    from eval_lab.db import session_scope
    from eval_lab.orm import PromptTemplate

    with session_scope() as s:
        _, version, _ = make_smoke(s)
        model = make_model(s, tmp_path / "iso.gguf", runtime="mock", name="Isolation mock")
        mid, vid = model.id, version.id
        tpl = s.scalar(select(PromptTemplate).where(PromptTemplate.mode == "model_only"))
        tpl_id = tpl.id
    b = new_ws(client, "Beta experiment")
    body = {"name": "Borrowed", "workspace_id": b["id"], "model_ids": [mid],
            "benchmark_version_ids": [vid], "prompt_template_id": tpl_id, "split": "validation",
            "generation": {"n_ctx": 2048}}
    r = client.post("/api/experiments", json=body)
    assert r.status_code == 400, r.text
    assert "different workspace" in r.json()["detail"]

    default = default_ws(client)
    body["workspace_id"] = default["id"]
    created = client.post("/api/experiments", json=body)
    assert created.status_code == 200, created.text
    exp_id = created.json()["id"]
    assert client.get(f"/api/experiments/{exp_id}?workspace_id={b['id']}").status_code == 404
    assert client.get(f"/api/experiments/{exp_id}?workspace_id={default['id']}").status_code == 200
