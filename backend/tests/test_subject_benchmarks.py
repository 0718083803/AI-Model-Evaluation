from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "datasets" / "five_subject"


def default_ws(client):
    return client.get("/api/workspaces").json()[0]


def fields():
    return [
        {"source": "id", "target": "record_id", "role": "id"},
        {"source": "question", "target": "question", "role": "input", "required": True},
        {"source": "answer", "target": "answer", "role": "reference", "required": True},
        {"source": "split", "role": "split"},
        {"source": "topic", "target": "topic", "role": "metadata"},
        {"source": "difficulty", "target": "difficulty", "role": "metadata"},
        {"source": "verification_status", "target": "verification_status", "role": "metadata"},
        {"source": "evaluation", "target": "evaluation", "role": "metadata"},
    ]


def import_subject(client, ws_id, name, code, status="automatically_checked"):
    rows = [
        {"id": f"{code}-001", "question": f"{name} question one", "answer": "Dry-run response. This is not a model output.",
         "split": "test", "topic": "topic-a", "difficulty": "easy", "verification_status": status,
         "evaluation": {"method": "human", "max_score": 2}},
        {"id": f"{code}-002", "question": f"{name} question two", "answer": "Dry-run response. This is not a model output.",
         "split": "test", "topic": "topic-b", "difficulty": "medium", "verification_status": status},
        {"id": f"{code}-003", "question": f"{name} question three", "answer": "Dry-run response. This is not a model output.",
         "split": "train", "topic": "topic-a", "difficulty": "easy", "verification_status": status},
    ]
    body = {"workspace_id": ws_id, "dataset_name": f"Nexora {name} Benchmark", "task_type": "qa",
            "records": rows, "fields": fields(), "require_reference": True, "deduplicate": True,
            "evaluation": {"method": "normalized_match", "max_score": 1}}
    resp = client.post("/api/datasets/manual", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def make_mock_model():
    from eval_lab.db import session_scope
    from eval_lab.orm import LLMModel

    with session_scope() as s:
        m = LLMModel(name="Subject mock", source_type="local_import", runtime="mock", verification_status="load_ok")
        s.add(m)
        s.flush()
        return m.id


def wait_job(client, job_id):
    import time

    for _ in range(200):
        j = client.get(f"/api/jobs/{job_id}").json()
        if j["status"] not in ("queued", "running"):
            return j
        time.sleep(0.03)
    raise AssertionError("job did not finish")


def test_five_subject_artifacts_are_complete_and_pending_review():
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["total_questions"] == 250
    assert "PENDING HUMAN REVIEW" in manifest["status"]
    seen = set()
    for card in manifest["subjects"]:
        rows = json.loads((DATA / card["subject"].lower() / "questions.v1.0.0.json").read_text(encoding="utf-8"))
        assert len(rows) == 50
        assert card["split_counts"] == {"train": 30, "dev": 10, "test": 10}
        assert {r["verification_status"] for r in rows} == {"automatically_checked"}
        assert {r["review_status"] for r in rows} == {"pending_human_review"}
        assert len({r["id"] for r in rows}) == 50
        assert len({r["question"] for r in rows}) == 50
        for r in rows:
            assert r["reference_answer"] and r["reference_explanation"]
            assert sum(x["marks"] for x in r["rubric"]) == r["max_marks"]
            assert r["evaluation"]["max_score"] == r["max_marks"]
            assert r["dataset_version"] == "1.0.0"
            assert "Original question" in r["provenance"]
            assert r["id"] not in seen
            seen.add(r["id"])
    assert len(seen) == 250


def test_cards_report_matching_source_and_canonical_hashes():
    spec = importlib.util.spec_from_file_location("build_datasets", ROOT / "scripts" / "build_five_subject_datasets.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    for slug in ("mathematics", "english", "geography", "history", "chemistry"):
        card = json.loads((DATA / slug / "card.json").read_text(encoding="utf-8"))
        rows = json.loads((DATA / slug / "questions.v1.0.0.json").read_text(encoding="utf-8"))
        source = hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        assert card["source_rows_sha256"] == source
        assert card["canonical_dataset_sha256"] == build.canonical_hash(rows)
        assert "dataset_sha256" not in card


def test_approval_gate_freeze_and_subject_isolation(client):
    ws = default_ws(client)
    mock_model = make_mock_model()
    math = import_subject(client, ws["id"], "Mathematics", "MATH")
    english = import_subject(client, ws["id"], "English", "ENG")

    cards = client.get(f"/api/subject-benchmarks?workspace_id={ws['id']}").json()
    by_subject = {s["subject"]: s for s in cards["subjects"]}
    assert by_subject["mathematics"]["latest"]["total"] == 3
    assert by_subject["english"]["latest"]["total"] == 3
    assert by_subject["mathematics"]["latest"]["total"] == math["imported"]
    assert by_subject["mathematics"]["latest"]["pending"] == 3
    assert by_subject["english"]["latest"]["pending"] == 3

    # Pending questions cannot be frozen.
    blocked = client.post(f"/api/dataset-versions/{math['version_id']}/freeze?workspace_id={ws['id']}")
    assert blocked.status_code == 400
    assert "approved for benchmarking" in blocked.json()["detail"]

    # Rejection also blocks.
    recs = client.get(f"/api/dataset-versions/{english['version_id']}/records?workspace_id={ws['id']}").json()["records"]
    rejected = client.post(f"/api/dataset-versions/{english['version_id']}/review?workspace_id={ws['id']}",
                           json={"record_ids": [recs[0]["id"]], "status": "rejected"})
    assert rejected.status_code == 200
    still = client.post(f"/api/dataset-versions/{english['version_id']}/freeze?workspace_id={ws['id']}")
    assert still.status_code == 400

    # Approve every Mathematics record, then freeze.
    mrecs = client.get(f"/api/dataset-versions/{math['version_id']}/records?workspace_id={ws['id']}").json()["records"]
    approved = client.post(f"/api/dataset-versions/{math['version_id']}/review?workspace_id={ws['id']}",
                           json={"record_ids": [r["id"] for r in mrecs], "status": "approved_for_benchmarking",
                                 "note": "test review"})
    assert approved.status_code == 200 and approved.json()["updated"] == 3
    frozen = client.post(f"/api/dataset-versions/{math['version_id']}/freeze?workspace_id={ws['id']}")
    assert frozen.status_code == 200, frozen.text
    assert frozen.json()["status"] == "frozen"

    created = client.post("/api/experiments", json={
        "name": "Math isolation run", "workspace_id": ws["id"], "dataset_version_id": math["version_id"],
        "model_ids": [mock_model], "split": "test", "repeats": 1,
    })
    assert created.status_code == 200, created.text
    job = wait_job(client, created.json()["job_id"])
    assert job["status"] == "completed"
    rows = client.get(f"/api/experiments/{created.json()['id']}/responses?workspace_id={ws['id']}").json()
    assert len(rows) == 2  # test split only, not the train record
    assert {r["external_id"] for r in rows} == {"MATH-001", "MATH-002"}
    by_id = {r["external_id"]: r for r in rows}
    # Per-record evaluator override: MATH-001 is human, MATH-002 uses the dataset default.
    assert by_id["MATH-001"]["outcome"] == "pending_review"
    assert by_id["MATH-002"]["outcome"] == "correct"
    assert by_id["MATH-002"]["method"] == "normalized_match"


def test_duplicate_records_are_rejected_on_import(client):
    ws = default_ws(client)
    body = {"workspace_id": ws["id"], "dataset_name": "Duplicate check", "task_type": "qa",
            "records": [
                {"id": "D-1", "question": "Same question?", "answer": "Same", "split": "test"},
                {"id": "D-2", "question": "Same question?", "answer": "Same", "split": "test"},
            ],
            "fields": [
                {"source": "id", "target": "record_id", "role": "id"},
                {"source": "question", "target": "question", "role": "input", "required": True},
                {"source": "answer", "target": "answer", "role": "reference", "required": True},
                {"source": "split", "role": "split"},
            ], "deduplicate": True}
    resp = client.post("/api/datasets/manual", json=body)
    assert resp.status_code == 200, resp.text
    assert resp.json()["imported"] == 1
    assert resp.json()["duplicates"] == 1
