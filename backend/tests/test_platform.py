"""Universal evaluation platform regression tests.

Covers workspaces, dataset imports/versions/splits, evaluator semantics, generic
experiments end to end with a dry-run (mock) model, human review, exports and
migration idempotence. No real inference is claimed: mock responses keep
real_inference=False.
"""
from __future__ import annotations

import base64
import io
import time
from types import SimpleNamespace

import pytest

QA_FIELDS = [
    {"source": "id", "target": "record_id", "role": "id"},
    {"source": "question", "target": "prompt", "role": "input", "required": True},
    {"source": "answer", "target": "answer", "role": "reference"},
    {"source": "category", "target": "category", "role": "metadata"},
    {"source": "difficulty", "target": "difficulty", "role": "metadata"},
]


def wait_job(client, jid, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/api/jobs/{jid}").json()
        if j["status"] not in ("queued", "running"):
            return j
        time.sleep(0.05)
    raise TimeoutError(jid)


def default_ws(client):
    rows = client.get("/api/workspaces").json()
    return next(w for w in rows if w["is_default"])


def import_csv(client, workspace_id, csv_text, name="QA set", task_type="qa", **extra):
    body = {"workspace_id": workspace_id, "dataset_name": name, "task_type": task_type,
            "filename": "qa.csv", "content_text": csv_text, "fields": QA_FIELDS, **extra}
    resp = client.post("/api/datasets/import", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def make_mock_model(name="Mock candidate"):
    from eval_lab.db import session_scope
    from eval_lab.orm import LLMModel

    with session_scope() as s:
        m = LLMModel(name=name, source_type="local_import", runtime="mock", verification_status="load_ok")
        s.add(m)
        s.flush()
        return m.id


def run_generic_experiment(client, ws_id, version_id, model_id, *, name="Mock run", blind=False, evaluation=None,
                           repeats=1):
    body = {"name": name, "workspace_id": ws_id, "dataset_version_id": version_id,
            "model_ids": [model_id], "split": "all", "repeats": repeats, "blind": blind}
    if evaluation:
        body["evaluation"] = evaluation
    created = client.post("/api/experiments", json=body)
    assert created.status_code == 200, created.text
    payload = created.json()
    assert payload["kind"] == "dataset"
    job = wait_job(client, payload["job_id"])
    assert job["status"] == "completed", job
    return payload["id"]


@pytest.fixture()
def mock_model(client):
    return make_mock_model()


# ------------------------------------------------------------------ workspaces
def test_workspace_isolation_safeguards_and_duplicate(client):
    ws = default_ws(client)
    created = client.post("/api/workspaces", json={"name": "Alpha", "description": "test", "kind": "general"})
    assert created.status_code == 200, created.text
    alpha = created.json()
    assert alpha["kind"] == "general"

    imported = import_csv(client, alpha["id"], "id,question,answer,category,difficulty\n1,What is 2+2?,4,arithmetic,easy\n")
    alpha_dataset = imported["dataset_id"]

    in_alpha = client.get(f"/api/datasets?workspace_id={alpha['id']}").json()
    assert any(d["id"] == alpha_dataset for d in in_alpha)
    in_default = client.get(f"/api/datasets?workspace_id={ws['id']}").json()
    assert all(d["id"] != alpha_dataset for d in in_default)

    cross = client.get(f"/api/datasets/{alpha_dataset}?workspace_id={ws['id']}")
    assert cross.status_code == 404

    archived_default = client.post(f"/api/workspaces/{ws['id']}/archive")
    assert archived_default.status_code == 400
    deleted_default = client.delete(f"/api/workspaces/{ws['id']}")
    assert deleted_default.status_code == 400
    blocked = client.delete(f"/api/workspaces/{alpha['id']}")
    assert blocked.status_code == 400
    assert "not empty" in blocked.json()["detail"]

    dup = client.post(f"/api/workspaces/{alpha['id']}/duplicate", json={"include_datasets": True})
    assert dup.status_code == 200, dup.text
    copied = dup.json()
    assert copied["id"] != alpha["id"]
    copied_datasets = client.get(f"/api/datasets?workspace_id={copied['id']}").json()
    assert len(copied_datasets) == 1
    assert copied_datasets[0]["id"] != alpha_dataset

    archived = client.post(f"/api/workspaces/{alpha['id']}/archive")
    assert archived.status_code == 200
    empty = client.post("/api/workspaces", json={"name": "Empty", "kind": "general"}).json()
    assert client.delete(f"/api/workspaces/{empty['id']}").status_code == 200


# ------------------------------------------------------------------ imports
def test_import_preview_rejections_dedupe_freeze_and_export(client):
    ws = default_ws(client)
    csv_text = ("id,question,answer,category,difficulty\n"
                "1,What is 2+2?,4,arithmetic,easy\n"
                "2,Capital of Zimbabwe?,Harare,geography,easy\n"
                "3,What is H2O?,Water,science,easy\n"
                "4,Duplicate question,4,arithmetic,easy\n")
    # duplicate row is an exact copy of row 1's prompt/answer
    csv_text = csv_text.replace("4,Duplicate question,4,arithmetic,easy", "4,What is 2+2?,4,arithmetic,easy")
    csv_text += "5,Missing answer,,science,easy\n"

    preview = client.post("/api/datasets/import/preview",
                          json={"filename": "qa.csv", "content_text": csv_text, "task_type": "qa"})
    assert preview.status_code == 200, preview.text
    p = preview.json()
    assert p["columns"] == ["id", "question", "answer", "category", "difficulty"]
    assert p["row_count"] == 5
    assert any(f["target"] == "prompt" for f in p["suggested_fields"])

    imported = import_csv(client, ws["id"], csv_text, require_reference=True, deduplicate=True)
    assert imported["total_rows"] == 5
    assert imported["imported"] == 3
    # duplicates are reported separately but also counted among the rejected rows
    assert imported["rejected"] == 2
    assert imported["duplicates"] == 1
    assert imported["status"] == "completed_with_rejections"

    ds = client.get(f"/api/datasets/{imported['dataset_id']}?workspace_id={ws['id']}").json()
    version = ds["latest_version"]
    assert version["record_count"] == 3
    assert version["computed_stats"]["missing_reference"] == 0

    history = client.get(f"/api/datasets/{imported['dataset_id']}/imports?workspace_id={ws['id']}").json()
    assert len(history) == 1
    errors = client.get(f"/api/dataset-imports/{history[0]['id']}/errors.csv?workspace_id={ws['id']}")
    assert errors.status_code == 200
    assert "missing" in errors.text.lower()

    frozen = client.post(f"/api/dataset-versions/{imported['version_id']}/freeze?workspace_id={ws['id']}")
    assert frozen.status_code == 200, frozen.text
    assert frozen.json()["status"] == "frozen"

    records = client.get(f"/api/dataset-versions/{imported['version_id']}/records?workspace_id={ws['id']}").json()
    rid = records["records"][0]["id"]
    immutable = client.patch(f"/api/dataset-records/{rid}?workspace_id={ws['id']}", json={"split": "train"})
    assert immutable.status_code == 400

    exported = client.get(f"/api/dataset-versions/{imported['version_id']}/export.csv?workspace_id={ws['id']}")
    assert exported.status_code == 200
    assert "What is 2+2?" in exported.text
    js = client.get(f"/api/dataset-versions/{imported['version_id']}/export.json?workspace_id={ws['id']}")
    assert js.status_code == 200 and "records" in js.text


def test_fully_rejected_import_creates_no_dataset_or_version(client):
    ws = default_ws(client)
    before = client.get(f"/api/datasets?workspace_id={ws['id']}").json()
    rejected_csv = ("id,question,answer,category,difficulty\n"
                    "1,Question one?,,arithmetic,easy\n"
                    "2,Question two?,,science,easy\n")
    body = {"workspace_id": ws["id"], "dataset_name": "Rejected set", "task_type": "qa",
            "filename": "bad.csv", "content_text": rejected_csv, "fields": QA_FIELDS,
            "require_reference": True, "deduplicate": False}
    failed = client.post("/api/datasets/import", json=body)
    assert failed.status_code == 400, failed.text
    detail = failed.json()["detail"]
    assert "No rows were accepted" in detail and "no dataset or version was created" in detail
    after = client.get(f"/api/datasets?workspace_id={ws['id']}").json()
    assert len(after) == len(before)
    assert all(d["name"] != "Rejected set" for d in after)

    good = import_csv(client, ws["id"], "id,question,answer,category,difficulty\n1,What is 2+2?,4,arithmetic,easy\n",
                      name="Existing target")
    versions_before = client.get(f"/api/datasets/{good['dataset_id']}?workspace_id={ws['id']}").json()["versions"]
    body["dataset_id"] = good["dataset_id"]
    failed_existing = client.post("/api/datasets/import", json=body)
    assert failed_existing.status_code == 400
    versions_after = client.get(f"/api/datasets/{good['dataset_id']}?workspace_id={ws['id']}").json()["versions"]
    assert len(versions_after) == len(versions_before)


def test_partial_import_still_accepts_valid_rows(client):
    ws = default_ws(client)
    mixed = ("id,question,answer,category,difficulty\n"
             "1,What is 2+2?,4,arithmetic,easy\n"
             "2,Question without answer?,,science,easy\n"
             "3,Capital of Zimbabwe?,Harare,geography,easy\n")
    imported = import_csv(client, ws["id"], mixed, name="Partial set", require_reference=True, deduplicate=False)
    assert imported["imported"] == 2
    assert imported["rejected"] == 1
    assert imported["status"] == "completed_with_rejections"
    ds = client.get(f"/api/datasets/{imported['dataset_id']}?workspace_id={ws['id']}").json()
    assert ds["latest_version"]["record_count"] == 2


def test_import_rejects_invalid_headers_and_malformed_data(client):
    ws = default_ws(client)
    before = client.get(f"/api/datasets?workspace_id={ws['id']}").json()
    cases = [
        ("wrong_headers.csv", "id,answer\n1,4\n"),
        ("malformed.json", "{not valid json"),
        ("empty.csv", ""),
    ]
    for filename, text in cases:
        resp = client.post("/api/datasets/import", json={
            "workspace_id": ws["id"], "dataset_name": f"Bad {filename}", "task_type": "qa",
            "filename": filename, "content_text": text, "fields": QA_FIELDS,
            "require_reference": True, "deduplicate": False,
        })
        assert resp.status_code == 400, (filename, resp.text)
        assert resp.json()["detail"]
    after = client.get(f"/api/datasets?workspace_id={ws['id']}").json()
    assert len(after) == len(before)


def test_preview_supports_json_jsonl_and_xlsx(client):
    rows = [{"question": "Q1", "answer": "A1"}, {"question": "Q2", "answer": "A2"}]
    as_json = client.post("/api/datasets/import/preview", json={"filename": "d.json", "content_text": __import__("json").dumps(rows)})
    assert as_json.status_code == 200 and as_json.json()["row_count"] == 2

    as_jsonl = client.post("/api/datasets/import/preview",
                           json={"filename": "d.jsonl", "content_text": '{"question":"Q1"}\n{"question":"Q2"}\n'})
    assert as_jsonl.status_code == 200 and as_jsonl.json()["row_count"] == 2

    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    sh = wb.active
    sh.append(["question", "answer"])
    sh.append(["Q1", "A1"])
    sh.append(["Q2", "A2"])
    buf = io.BytesIO()
    wb.save(buf)
    xlsx = client.post("/api/datasets/import/preview", json={
        "filename": "d.xlsx", "content_base64": base64.b64encode(buf.getvalue()).decode()})
    assert xlsx.status_code == 200, xlsx.text
    assert xlsx.json()["row_count"] == 2


def test_splits_are_seeded_reproducible_and_stratified(client):
    ws = default_ws(client)
    lines = ["id,question,answer,category,difficulty"]
    for i in range(20):
        lines.append(f"{i},Question {i}?,Answer {i},{'math' if i % 2 else 'science'},easy")
    imported = import_csv(client, ws["id"], "\n".join(lines) + "\n", name="Split set")

    def assign(strategy, seed, **kw):
        r = client.post(f"/api/dataset-versions/{imported['version_id']}/splits?workspace_id={ws['id']}",
                        json={"strategy": strategy, "seed": seed, **kw})
        assert r.status_code == 200, r.text
        return {x["id"]: x["split"] for x in
                client.get(f"/api/dataset-versions/{imported['version_id']}/records?limit=100&workspace_id={ws['id']}").json()["records"]}

    first = assign("random", 7, ratios={"test": 0.5, "dev": 0.25, "train": 0.25})
    again = assign("random", 7, ratios={"test": 0.5, "dev": 0.25, "train": 0.25})
    assert first == again
    counts = {s: list(first.values()).count(s) for s in ("test", "dev", "train")}
    assert counts == {"test": 10, "dev": 5, "train": 5}

    stratified = assign("stratified", 3, ratios={"test": 0.5, "dev": 0.5}, stratify_by="category")
    science = {r: s for r, s in stratified.items() if first[r] != "train"}
    assert set(stratified.values()) == {"test", "dev"}

    manual_target = next(iter(stratified))
    manual = client.post(f"/api/dataset-versions/{imported['version_id']}/splits?workspace_id={ws['id']}",
                         json={"strategy": "manual", "assignments": [{"record_id": manual_target, "split": "train"}]})
    assert manual.status_code == 200, manual.text
    bumped = {x["id"]: x["split"] for x in
              client.get(f"/api/dataset-versions/{imported['version_id']}/records?limit=100&workspace_id={ws['id']}").json()["records"]}
    assert bumped[manual_target] == "train"


# ------------------------------------------------------------------ evaluators
def _rec(prompt, ref, label=None, meta=None):
    reference = dict(ref)
    if label:
        reference["label"] = label
    return SimpleNamespace(input={"prompt": prompt}, reference=reference, metadata_json=meta or {})


def test_deterministic_evaluators_never_score_missing_references():
    from eval_lab.platform import evaluators

    schema = {"task_type": "qa", "evaluation": {"method": "normalized_match", "max_score": 1}}
    assert evaluators.evaluate(_rec("Q", {"answer": "Harare"}), schema, "  harare ").outcome == "correct"
    assert evaluators.evaluate(_rec("Q", {"answer": "Harare"}), schema, "Bulawayo").score == 0.0
    assert evaluators.evaluate(_rec("Q", {"answer": "Harare"}), schema, "").outcome == "unanswered"
    missing = evaluators.evaluate(_rec("Q", {}), schema, "anything")
    assert missing.outcome == "skipped" and missing.score is None

    numeric = {"task_type": "qa", "evaluation": {"method": "numeric", "expected": 5, "tolerance": 0.01, "max_score": 2}}
    assert evaluators.evaluate(_rec("Q", {}), numeric, "the answer is 5.0").score == 2.0
    assert evaluators.evaluate(_rec("Q", {}), numeric, "6").outcome == "incorrect"

    js = {"task_type": "structured_output", "evaluation": {
        "method": "json_schema", "schema": {"type": "object", "required": ["name"],
                                            "properties": {"name": {"type": "string"}, "n": {"type": "integer"}}}}}
    assert evaluators.evaluate(_rec("Q", {}), js, '{"name":"x","n":2}').outcome == "correct"
    bad = evaluators.evaluate(_rec("Q", {}), js, '{"n":"two"}')
    assert bad.outcome == "incorrect" and "missing required" in bad.explanation

    cls = {"task_type": "classification", "labels": ["A", "B"], "evaluation": {"method": "classification", "max_score": 1}}
    assert evaluators.evaluate(_rec("Q", {}, label="B"), cls, "Label: B").outcome == "correct"
    assert evaluators.evaluate(_rec("Q", {}, label="B"), cls, "A").outcome == "incorrect"

    f1 = {"task_type": "summarisation", "evaluation": {"method": "reference_tokens", "min_f1": 0.5, "max_score": 1}}
    v = evaluators.evaluate(_rec("Q", {"summary": "water moves by osmosis through a membrane"}),
                            f1, "osmosis moves water through a membrane")
    assert v.method == "reference_tokens" and v.score is not None and v.raw["metric"] == "token_f1"

    code = {"task_type": "code_generation", "evaluation": {"method": "code_tests", "max_score": 1}}
    skipped = evaluators.evaluate(_rec("Q", {}), code, "print(1)")
    assert skipped.outcome == "skipped" and skipped.score is None


def test_unscored_rows_are_excluded_from_score_denominator():
    from eval_lab.platform.generic_scoring import _academic

    a = _academic([
        {"outcome": "correct", "score": 1.0, "max_score": 1.0, "response_status": "ok", "needs_human_review": False, "real_inference": False},
        {"outcome": "skipped", "score": None, "max_score": 1.0, "response_status": "ok", "needs_human_review": True, "real_inference": False},
    ])
    assert a["n_responses"] == 2 and a["n_scored"] == 1
    assert a["score_pct"] == 100.0 and a["coverage_pct"] == 50.0
    assert a["unscored"] == 1 and a["skipped"] == 1


# ------------------------------------------------------------------ experiment lifecycle
def test_generic_experiment_mock_end_to_end_review_and_immutability(client, mock_model):
    ws = default_ws(client)
    csv_text = ("id,question,answer,category,difficulty\n"
                "1,What is 2+2?,4,arithmetic,easy\n"
                "2,Capital of Zimbabwe?,Harare,geography,easy\n"
                "3,What is H2O?,Water,science,easy\n")
    imported = import_csv(client, ws["id"], csv_text, require_reference=True, deduplicate=False)
    assert imported["imported"] == 3
    frozen = client.post(f"/api/dataset-versions/{imported['version_id']}/freeze?workspace_id={ws['id']}")
    assert frozen.status_code == 200

    exp_id = run_generic_experiment(client, ws["id"], imported["version_id"], mock_model, blind=True)
    summary = client.get(f"/api/experiments/{exp_id}?reveal_hidden=true").json()
    assert summary["experiment"]["kind"] == "dataset"
    assert summary["n_rows"] == 3
    model = summary["models"][0]
    assert model["academic"]["n_responses"] == 3
    assert model["academic"]["real_inference_responses"] == 0
    assert model["model_name"] == "Mock candidate"
    assert model["is_dry_run"] is True
    assert model["deployment"]["unavailable_metrics"]

    hidden = client.get(f"/api/experiments/{exp_id}").json()
    assert hidden["models"][0]["model_name"] == "Candidate-1"
    assert hidden["models"][0]["identity_hidden"] is True

    immutability = client.post(f"/api/experiments/{exp_id}/start")
    assert immutability.status_code == 400
    assert "immutable" in immutability.json()["detail"].lower()

    dup = client.post(f"/api/experiments/{exp_id}/duplicate", json={"name": "Mock copy"})
    assert dup.status_code == 200, dup.text
    assert client.get(f"/api/experiments/{dup.json()['id']}").json()["experiment"]["status"] == "draft"

    responses = client.get(f"/api/experiments/{exp_id}/responses?reveal_hidden=true").json()
    assert len(responses) == 3
    rid = responses[0]["response_id"]
    detail = client.get(f"/api/responses/{rid}?reveal_hidden=true").json()
    assert detail["kind"] == "dataset" and detail["input"]["prompt"]
    assert detail["evaluations"]

    review = client.get(f"/api/human-review?workspace_id={ws['id']}").json()
    assert any(item["response_id"] == rid for item in review["items"])
    accepted = client.post(f"/api/generic-responses/{rid}/review?workspace_id={ws['id']}",
                           json={"status": "accepted", "comment": "checked"})
    assert accepted.status_code == 200, accepted.text
    marked = client.post(f"/api/generic-responses/{rid}/human-mark?workspace_id={ws['id']}",
                         json={"score": 1.0, "comment": "human override", "reviewer": "reviewer-1"})
    assert marked.status_code == 200, marked.text
    after = client.get(f"/api/experiments/{exp_id}?reveal_hidden=true").json()
    assert after["models"][0]["academic"]["n_scored"] == 3

    comparison = client.get(f"/api/experiments/{exp_id}/comparison?reveal_hidden=true").json()
    assert len(comparison["rows"]) == 3
    assert comparison["columns"] == ["Mock candidate"]

    for fmt in ("csv", "json", "jsonl", "md", "html", "xlsx", "pdf"):
        exported = client.get(f"/api/experiments/{exp_id}/export.{fmt}?include_hidden=true")
        assert exported.status_code == 200, (fmt, exported.text[:200])
        assert len(exported.content) > 0


def test_review_with_mark_is_atomic_and_keeps_automatic_evidence(client, mock_model):
    ws = default_ws(client)
    imported = import_csv(client, ws["id"], "id,question,answer,category,difficulty\n1,What is 2+2?,4,arithmetic,easy\n")
    client.post(f"/api/dataset-versions/{imported['version_id']}/freeze?workspace_id={ws['id']}")
    exp_id = run_generic_experiment(client, ws["id"], imported["version_id"], mock_model)
    rid = client.get(f"/api/experiments/{exp_id}/responses?reveal_hidden=true").json()[0]["response_id"]
    before = client.get(f"/api/responses/{rid}?workspace_id={ws['id']}").json()
    automatic_before = [e for e in before["evaluations"] if e["role"] != "human"]
    assert before["response"]["review_status"] == "pending" and automatic_before

    bad_score = client.post(f"/api/generic-responses/{rid}/review?workspace_id={ws['id']}",
                            json={"status": "accepted", "score": 99.0})
    assert bad_score.status_code == 400
    unchanged = client.get(f"/api/responses/{rid}?workspace_id={ws['id']}").json()
    assert unchanged["response"]["review_status"] == "pending"
    assert not [e for e in unchanged["evaluations"] if e["role"] == "human"]
    assert len(unchanged["evaluations"]) == len(before["evaluations"])

    bad_status = client.post(f"/api/generic-responses/{rid}/review?workspace_id={ws['id']}",
                             json={"status": "not-a-status", "score": 0.5})
    assert bad_status.status_code == 400
    still = client.get(f"/api/responses/{rid}?workspace_id={ws['id']}").json()
    assert still["response"]["review_status"] == "pending"
    assert not [e for e in still["evaluations"] if e["role"] == "human"]

    saved = client.post(f"/api/generic-responses/{rid}/review?workspace_id={ws['id']}",
                        json={"status": "accepted", "score": 0.25, "comment": "partly right",
                              "reviewer": "reviewer-2"})
    assert saved.status_code == 200, saved.text
    payload = saved.json()
    assert payload["review_status"] == "accepted" and payload["human_evaluation"]["score"] == 0.25
    after = client.get(f"/api/responses/{rid}?workspace_id={ws['id']}").json()
    assert after["response"]["review_status"] == "accepted"
    assert len([e for e in after["evaluations"] if e["role"] == "human"]) == 1
    assert [e["id"] for e in automatic_before] == [e["id"] for e in after["evaluations"] if e["role"] != "human"]


def test_summary_counts_distinguish_response_and_question_rows(client, mock_model):
    ws = default_ws(client)
    imported = import_csv(client, ws["id"],
                          "id,question,answer,category,difficulty\n"
                          "1,What is 2+2?,4,arithmetic,easy\n"
                          "2,Capital of Zimbabwe?,Harare,geography,easy\n")
    client.post(f"/api/dataset-versions/{imported['version_id']}/freeze?workspace_id={ws['id']}")
    exp_id = run_generic_experiment(client, ws["id"], imported["version_id"], mock_model, repeats=2)
    summary = client.get(f"/api/experiments/{exp_id}?workspace_id={ws['id']}").json()
    assert summary["n_response_rows"] == 4
    assert summary["n_question_rows"] == 2
    assert summary["n_rows"] == summary["n_response_rows"] == 4
    assert summary["counts"]["response_rows"] == 4
    assert summary["counts"]["question_rows"] == 2


def test_judge_may_not_evaluate_its_own_model(client, mock_model):
    from eval_lab.db import session_scope
    from eval_lab.orm import ProviderConfig

    ws = default_ws(client)
    imported = import_csv(client, ws["id"], "id,question,answer,category,difficulty\n1,What is 2+2?,4,arithmetic,easy\n")
    client.post(f"/api/dataset-versions/{imported['version_id']}/freeze?workspace_id={ws['id']}")
    with session_scope() as s:
        p = ProviderConfig(name="Mock candidate", kind="mock", is_external=False, model_name="Mock candidate")
        s.add(p)
        s.flush()
        pid = p.id
    resp = client.post("/api/experiments", json={
        "name": "Self judge", "workspace_id": ws["id"], "dataset_version_id": imported["version_id"],
        "model_ids": [mock_model], "split": "all", "judge_provider_id": pid})
    assert resp.status_code == 400
    assert "may not judge its own" in resp.json()["detail"]


def test_workspace_analytics_and_platform_overview(client):
    ws = default_ws(client)
    imported = import_csv(client, ws["id"], "id,question,answer,category,difficulty\n1,Q?,A,science,easy\n")
    client.post(f"/api/dataset-versions/{imported['version_id']}/freeze?workspace_id={ws['id']}")
    a = client.get(f"/api/workspaces/{ws['id']}/analytics").json()
    assert a["datasets"]["total"] >= 1
    assert a["datasets"]["records"] >= 1
    assert a["workspace"]["kind"] == "education"
    ov = client.get(f"/api/platform/overview?workspace_id={ws['id']}").json()
    assert ov["analytics"]["workspace"]["id"] == ws["id"]


# ------------------------------------------------------------------ migrations
def test_migrations_are_idempotent_and_seed_one_default_workspace(db_ready):
    from sqlalchemy import func, select

    from eval_lab.db import migrate, session_scope
    from eval_lab.orm import Workspace

    migrate()
    migrate()
    with session_scope() as s:
        assert s.scalar(select(func.count(Workspace.id))) == 1
        ws = s.scalar(select(Workspace).where(Workspace.is_default.is_(True)))
        assert ws is not None and ws.kind == "education" and ws.slug == "education"


def test_legacy_database_filename_is_adopted_without_moving_it(data_dir):
    import sqlite3

    from sqlalchemy import text

    from eval_lab import db

    data_dir.mkdir(parents=True, exist_ok=True)
    legacy = data_dir / db.LEGACY_DB_FILENAME
    conn = sqlite3.connect(legacy)
    conn.execute("CREATE TABLE marker (value TEXT)")
    conn.execute("INSERT INTO marker VALUES ('kept')")
    conn.commit()
    conn.close()

    engine = db.get_engine()
    with engine.connect() as c:
        assert c.execute(text("SELECT value FROM marker")).scalar() == "kept"
    assert db.db_path().exists()
    assert legacy.exists()


def test_migration_5_neutralizes_legacy_branding(data_dir):
    import sqlite3

    from sqlalchemy import text

    from eval_lab import db

    conn = sqlite3.connect(db.db_path())
    conn.executescript(
        """
        CREATE TABLE schema_version (version INTEGER NOT NULL, applied_at TEXT, description TEXT);
        INSERT INTO schema_version VALUES (4, '2026-01-01', 'legacy');
        CREATE TABLE workspaces (id TEXT PRIMARY KEY, name TEXT, slug TEXT, description TEXT, kind TEXT,
                                 settings TEXT, is_default INTEGER, archived_at TEXT, created_at TEXT);
        INSERT INTO workspaces VALUES ('ws_old', 'Nexora', 'nexora', 'legacy', 'nexora', '{}', 1, NULL, '2026-01-01');
        CREATE TABLE prompt_templates (name TEXT, version INTEGER, mode TEXT, system_prompt TEXT, user_template TEXT);
        INSERT INTO prompt_templates VALUES ('Nexora tutor (retrieval)', 1, 'nexora_integrated',
                                             'You are Nexora, an offline study tutor.', 'Q: {question}');
        CREATE TABLE experiments (id TEXT PRIMARY KEY, mode TEXT);
        INSERT INTO experiments VALUES ('exp_old', 'nexora_integrated');
        """
    )
    conn.commit()
    conn.close()

    assert db.migrate() == db.MIGRATIONS[-1][0]
    engine = db.get_engine()
    with engine.connect() as c:
        ws = c.execute(text("SELECT name, slug, kind FROM workspaces WHERE id = 'ws_old'")).one()
        assert tuple(ws) == ("Education Workspace", "education", "education")
        tpl = c.execute(text("SELECT name, version, mode, system_prompt FROM prompt_templates")).one()
        assert tpl[0] == "Study tutor (retrieval)" and tpl[1] == 2 and tpl[2] == "education_integrated"
        assert "Nexora" not in tpl[3]
        assert c.execute(text("SELECT mode FROM experiments WHERE id = 'exp_old'")).scalar() == "education_integrated"
