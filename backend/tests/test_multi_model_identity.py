"""Phase 4: responses stay attached to the exact model that produced them.

Uses two dry-run models so the association plumbing is verifiable without inference.
Real two-model execution is resource-gated and documented in PHASE_4_HARDENING_REPORT.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).parent))
from test_platform import default_ws, import_csv, make_mock_model, wait_job  # noqa: E402

CSV_TEXT = ("id,question,answer,category,difficulty\n"
            "1,What is 2+2?,4,arithmetic,easy\n"
            "2,Capital of Zimbabwe?,Harare,geography,easy\n")


def test_two_models_keep_their_own_responses(client):
    from eval_lab.db import session_scope
    from eval_lab.orm import ExperimentModel, GenericResponse, LLMModel

    ws = default_ws(client)
    imported = import_csv(client, ws["id"], CSV_TEXT, name="Identity dataset")
    frozen = client.post(f"/api/dataset-versions/{imported['version_id']}/freeze?workspace_id={ws['id']}")
    assert frozen.status_code == 200, frozen.text
    a = make_mock_model(name="Candidate Alpha")
    b = make_mock_model(name="Candidate Beta")

    created = client.post("/api/experiments", json={
        "name": "Two model identity", "workspace_id": ws["id"], "dataset_version_id": imported["version_id"],
        "model_ids": [a, b], "split": "all", "repeats": 1, "start": True,
    })
    assert created.status_code == 200, created.text
    job = wait_job(client, created.json()["job_id"])
    assert job["status"] == "completed", job
    exp_id = created.json()["id"]

    rows = client.get(f"/api/experiments/{exp_id}/responses?workspace_id={ws['id']}").json()
    by_model: dict[str, set[str]] = {}
    for r in rows:
        by_model.setdefault(r["experiment_model_id"], set()).add(r["response_id"])
        assert r["model_name"] in ("Candidate Alpha", "Candidate Beta")

    with session_scope() as s:
        ems = {em.id: em for em in s.scalars(select(ExperimentModel))}
        assert {em.model_id for em in ems.values()} == {a, b}
        assert {em.model_snapshot["id"] for em in ems.values()} == {a, b}
        for em in ems.values():
            resps = list(s.scalars(select(GenericResponse).where(GenericResponse.experiment_model_id == em.id)))
            assert len(resps) == 2 and all(r.experiment_id == exp_id for r in resps)
            model = s.get(LLMModel, em.model_id)
            assert model is not None and em.model_snapshot["name"] == model.name
        assert set(by_model) == set(ems)
