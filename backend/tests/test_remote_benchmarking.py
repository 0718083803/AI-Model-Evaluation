from __future__ import annotations

import json
from datetime import datetime, timezone

from eval_lab.platform.remote_bench import CATALOG_BY_KEY, RESULTS_SCHEMA


def default_ws(client):
    return next(w for w in client.get("/api/workspaces").json() if w["is_default"])


FIELDS = [
    {"source": "id", "target": "record_id", "role": "id"},
    {"source": "question", "target": "question", "role": "input", "required": True},
    {"source": "answer", "target": "answer", "role": "reference", "required": True},
    {"source": "split", "role": "split"},
    {"source": "topic", "target": "topic", "role": "metadata"},
    {"source": "verification_status", "target": "verification_status", "role": "metadata"},
]


def import_and_freeze(client, ws_id, approved=True, dataset_name="Remote smoke"):
    status = "approved_for_benchmarking" if approved else "automatically_checked"
    records = [
        {"id": "REM-001", "question": "What is the capital of France?", "answer": "Paris",
         "split": "test", "topic": "geography", "verification_status": status},
        {"id": "REM-002", "question": "What is 2 + 2?", "answer": "4",
         "split": "test", "topic": "mathematics", "verification_status": status},
    ]
    body = {"workspace_id": ws_id, "dataset_name": dataset_name, "task_type": "qa",
            "records": records, "fields": FIELDS, "require_reference": True,
            "evaluation": {"method": "normalized_match", "max_score": 1}}
    imported = client.post("/api/datasets/manual", json=body)
    assert imported.status_code == 200, imported.text
    version_id = imported.json()["version_id"]
    if approved:
        frozen = client.post(f"/api/dataset-versions/{version_id}/freeze?workspace_id={ws_id}")
        assert frozen.status_code == 200, frozen.text
    return version_id


def prepare_run(client, ws_id, version_id, *, keys=None, repeats=2, record_ids=None):
    body = {"name": "Remote smoke run", "workspace_id": ws_id, "dataset_version_id": version_id,
            "split": "test", "model_keys": keys or ["qwen3-0.6b"], "repeats": repeats,
            "generation": {"temperature": 0.2, "max_tokens": 64, "n_ctx": 1024, "seed": 42}}
    if record_ids:
        body["record_ids"] = record_ids
    resp = client.post("/api/remote/runs", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def parse_bundle(text: str):
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    manifest = next(r for r in rows if r["type"] == "manifest")
    questions = [r for r in rows if r["type"] == "question"]
    return manifest, questions


def result_text(manifest, questions, *, overrides=None, bundle_sha=None, model_key="qwen3-0.6b"):
    entry = CATALOG_BY_KEY[model_key]
    now = datetime.now(timezone.utc).isoformat()
    man = {
        "type": "runtime_manifest",
        "schema_version": RESULTS_SCHEMA,
        "experiment_id": manifest["experiment_id"],
        "bundle_id": manifest["bundle_id"],
        "bundle_sha256": bundle_sha or manifest["bundle_sha256"],
        "dataset_version_id": manifest["dataset"]["version_id"],
        "dataset_sha256": manifest["dataset"]["sha256"],
        "real_inference": True,
        "generation": manifest["generation"],
        "model_key": model_key,
        "repo_id": entry["repo_id"],
        "model_revision": entry["revision"],
        "runtime": {"provider": "kaggle", "framework": "transformers", "framework_version": "4.51.0",
                    "device": "cuda", "dtype": "bfloat16", "load_time_ms": 8123.0},
        "hardware": {"gpu_name": "Tesla T4", "gpu_memory_mb": 15360,
                     "peak_gpu_memory_mb": 4210.5, "system_ram_peak_mb": 9123.0},
        "started_at": now, "finished_at": now,
    }
    rows = [man]
    answers = {"REM-001": "Paris", "REM-002": "4"}
    for q in questions:
        for repeat in range(manifest["repeats"]):
            row = {
                "type": "response", "record_id": q["record_id"], "repeat_index": repeat,
                "response_text": answers.get(q["external_id"], "x"), "status": "ok",
                "error": None, "prompt_sha256": q["prompt_sha256"],
                "ttft_ms": 120.0 + repeat, "latency_ms": 900.0 + repeat,
                "input_tokens": 24 + repeat, "completion_tokens": 4, "tokens_per_s": 11.5,
                "system_ram_mb": 9100.0, "peak_gpu_mem_mb": 4200.0,
                "started_at": now, "finished_at": now,
            }
            if overrides:
                row.update(overrides)
            rows.append(row)
    return "\n".join(json.dumps(r) for r in rows) + "\n"


def test_catalog_and_approved_bundle_roundtrip(client):
    ws = default_ws(client)
    version_id = import_and_freeze(client, ws["id"])
    models = client.get("/api/remote/models").json()["models"]
    assert {m["key"] for m in models} == set(CATALOG_BY_KEY)
    assert {m["key"] for m in models} == {
        "qwen3-0.6b", "gemma-3-1b-it", "qwen2.5-1.5b-instruct", "smollm2-1.7b-instruct"}
    assert "llama-3.2-1b-instruct" not in {m["key"] for m in models}
    expected_pins = {
        "qwen3-0.6b": ("Qwen/Qwen3-0.6B", "c1899de289a04d12100db370d81485cdf75e47ca"),
        "gemma-3-1b-it": ("google/gemma-3-1b-it", "dcc83ea841ab6100d6b47a070329e1ba4cf78752"),
        "qwen2.5-1.5b-instruct": ("Qwen/Qwen2.5-1.5B-Instruct", "989aa7980e4cf806f80c7fef2b1adb7bc71aa306"),
        "smollm2-1.7b-instruct": ("HuggingFaceTB/SmolLM2-1.7B-Instruct", "31b70e2e869a7173562077fd711b654946d38674"),
    }
    assert {m["key"]: (m["repo_id"], m["revision"]) for m in models} == expected_pins
    assert all(m["repo_id"].count("/") == 1 and len(m["revision"]) == 40 for m in models)

    prepared = prepare_run(client, ws["id"], version_id)
    assert prepared["question_count"] == 2
    assert prepared["models"] == ["qwen3-0.6b"]
    download = client.get(f"/api/remote/runs/{prepared['id']}/bundle?workspace_id={ws['id']}")
    assert download.status_code == 200, download.text
    manifest, questions = parse_bundle(download.text)
    assert manifest["approval"]["all_approved"] is True
    assert "timeout_s" in manifest and manifest["timeout_s"] > 0
    assert {q["external_id"] for q in questions} == {"REM-001", "REM-002"}
    assert all(q["reference"]["answer"] for q in questions)
    # Llama is no longer an accepted remote key.
    bad_model = client.post("/api/remote/runs", json={
        "name": "Excluded model", "workspace_id": ws["id"], "dataset_version_id": version_id,
        "split": "test", "model_keys": ["llama-3.2-1b-instruct"], "repeats": 1})
    assert bad_model.status_code == 400
    assert "Unknown remote model" in bad_model.json()["detail"]

    # The result manifest needs the bundle id/hash from the downloaded bundle.
    text = result_text(manifest, questions, bundle_sha=prepared["bundle_sha256"])
    imported = client.post(f"/api/remote/runs/{prepared['id']}/import?workspace_id={ws['id']}",
                           json={"results_jsonl": text})
    assert imported.status_code == 200, imported.text
    payload = imported.json()
    assert payload["imported_responses"] == 4
    assert payload["models_imported"] == 1
    assert payload["status"] == "completed"

    rows = client.get(f"/api/experiments/{prepared['id']}/responses?workspace_id={ws['id']}").json()
    assert len(rows) == 4
    assert {r["outcome"] for r in rows} == {"correct"}
    assert all(r["real_inference"] for r in rows)
    assert all(r["inference_provider"] == "remote_kaggle" for r in rows)
    assert {r["input_tokens"] for r in rows} == {24, 25}
    assert {r["external_id"] for r in rows} == {"REM-001", "REM-002"}

    summary = client.get(f"/api/experiments/{prepared['id']}?workspace_id={ws['id']}").json()
    model = summary["models"][0]
    assert model["deployment"]["cloud"]["hardware"]["gpu_name"] == "Tesla T4"
    assert model["deployment"]["cloud"]["repo_id"] == CATALOG_BY_KEY["qwen3-0.6b"]["repo_id"]
    assert model["deployment"]["peak_rss_mb"] == 9100.0
    assert model["deployment"]["mean_input_tokens"] == 24.5
    assert model["deployment"]["total_input_tokens"] == 98
    assert "GPU/VRAM metrics are not captured" not in model["deployment"]["unavailable_metrics"]
    assert summary["counts"]["response_rows"] == 4

    # A remote run never starts local inference.
    started = client.post(f"/api/experiments/{prepared['id']}/start?workspace_id={ws['id']}")
    assert started.status_code == 400
    assert "never run inference" in started.json()["detail"]

    # Importing the same model again is refused.
    again = client.post(f"/api/remote/runs/{prepared['id']}/import?workspace_id={ws['id']}",
                        json={"results_jsonl": text})
    assert again.status_code == 400
    assert "already imported" in again.json()["detail"]


def test_import_rejects_tampering_without_storing_rows(client):
    ws = default_ws(client)
    version_id = import_and_freeze(client, ws["id"])
    prepared = prepare_run(client, ws["id"], version_id, repeats=1)
    download = client.get(f"/api/remote/runs/{prepared['id']}/bundle?workspace_id={ws['id']}")
    manifest, questions = parse_bundle(download.text)
    good = result_text(manifest, questions, bundle_sha=prepared["bundle_sha256"])

    def attempt(text):
        return client.post(f"/api/remote/runs/{prepared['id']}/import?workspace_id={ws['id']}",
                           json={"results_jsonl": text})

    wrong_sha = result_text(manifest, questions, bundle_sha="0" * 64)
    assert attempt(wrong_sha).status_code == 400
    assert "checksum" in attempt(wrong_sha).json()["detail"]

    bad_prompt = result_text(manifest, questions, bundle_sha=prepared["bundle_sha256"],
                             overrides={"prompt_sha256": "f" * 64})
    assert attempt(bad_prompt).status_code == 400
    assert "prepared prompt" in attempt(bad_prompt).json()["detail"]

    lines = good.splitlines()
    missing = "\n".join(lines[:-1]) + "\n"
    resp = attempt(missing)
    assert resp.status_code == 400
    assert "incomplete" in resp.json()["detail"]

    dup = good + lines[-1] + "\n"
    resp = attempt(dup)
    assert resp.status_code == 400
    assert "duplicates" in resp.json()["detail"]

    bad_model = good.replace(CATALOG_BY_KEY["qwen3-0.6b"]["revision"], "a" * 40)
    resp = attempt(bad_model)
    assert resp.status_code == 400
    assert "different repository or revision" in resp.json()["detail"]

    mock = good.replace('"real_inference": true', '"real_inference": false')
    resp = attempt(mock)
    assert resp.status_code == 400
    assert "real model inference" in resp.json()["detail"]

    # Every rejection rolled back: no partial responses exist.
    rows = client.get(f"/api/experiments/{prepared['id']}/responses?workspace_id={ws['id']}").json()
    assert rows == []

    ok = attempt(good)
    assert ok.status_code == 200, ok.text
    assert ok.json()["imported_responses"] == 2


def test_record_subset_for_smoke_and_unknown_ids_rejected(client):
    ws = default_ws(client)
    version_id = import_and_freeze(client, ws["id"])
    subset = prepare_run(client, ws["id"], version_id, repeats=1, record_ids=["REM-001"])
    assert subset["question_count"] == 1
    bundle = client.get(f"/api/remote/runs/{subset['id']}/bundle?workspace_id={ws['id']}")
    manifest, questions = parse_bundle(bundle.text)
    assert [q["external_id"] for q in questions] == ["REM-001"]
    assert manifest["dataset"]["selected_records"] == 1

    body = {"name": "Bad subset", "workspace_id": ws["id"], "dataset_version_id": version_id,
            "split": "test", "model_keys": ["qwen3-0.6b"], "repeats": 1,
            "record_ids": ["REM-001", "NOT-IN-DATASET"]}
    resp = client.post("/api/remote/runs", json=body)
    assert resp.status_code == 400
    assert "not in split" in resp.json()["detail"]


def test_prepare_requires_frozen_and_approved_records(client):
    ws = default_ws(client)
    version_id = import_and_freeze(client, ws["id"], approved=False)
    body = {"name": "Blocked", "workspace_id": ws["id"], "dataset_version_id": version_id,
            "split": "test", "model_keys": ["qwen3-0.6b"], "repeats": 1}
    resp = client.post("/api/remote/runs", json=body)
    assert resp.status_code == 400
    assert "frozen" in resp.json()["detail"]

    # Approve but still do not freeze: approval alone is not enough.
    recs = client.get(f"/api/dataset-versions/{version_id}/records?workspace_id={ws['id']}").json()["records"]
    approved = client.post(f"/api/dataset-versions/{version_id}/review?workspace_id={ws['id']}",
                           json={"record_ids": [r["id"] for r in recs],
                                 "status": "approved_for_benchmarking"})
    assert approved.status_code == 200
    resp = client.post("/api/remote/runs", json=body)
    assert resp.status_code == 400
    assert "frozen" in resp.json()["detail"]


ALL_KEYS = ["qwen3-0.6b", "gemma-3-1b-it", "qwen2.5-1.5b-instruct", "smollm2-1.7b-instruct"]


def test_four_model_run_subject_progress_and_partial_imports(client):
    ws = default_ws(client)
    version_id = import_and_freeze(client, ws["id"], dataset_name="Nexora History Benchmark")
    prepared = prepare_run(client, ws["id"], version_id, keys=ALL_KEYS, repeats=1)
    assert prepared["models"] == ALL_KEYS
    bundle = client.get(f"/api/remote/runs/{prepared['id']}/bundle?workspace_id={ws['id']}")
    manifest, questions = parse_bundle(bundle.text)
    assert manifest["subject"] == "history"
    assert manifest["dataset"]["subject"] == "history"

    def run_row():
        runs = client.get(f"/api/remote/runs?workspace_id={ws['id']}").json()["runs"]
        return next(r for r in runs if r["id"] == prepared["id"])

    row = run_row()
    assert row["subject"] == "history" and row["subject_name"] == "History"
    assert row["dataset"]["name"] == "Nexora History Benchmark"
    assert row["dataset"]["version_id"] == version_id
    assert row["model_counts"] == {"total": 4, "completed": 0, "failed": 0, "pending": 4}
    assert row["status"] == "prepared"

    def import_model(key, **kw):
        text = result_text(manifest, questions, bundle_sha=prepared["bundle_sha256"], model_key=key, **kw)
        return client.post(f"/api/remote/runs/{prepared['id']}/import?workspace_id={ws['id']}",
                           json={"results_jsonl": text})

    for key in ALL_KEYS[:2]:
        r = import_model(key)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "partial"
    row = run_row()
    assert row["status"] == "partial"
    assert row["model_counts"] == {"total": 4, "completed": 2, "failed": 0, "pending": 2}

    failed = import_model(ALL_KEYS[2], overrides={
        "status": "runtime_failure", "response_text": None, "error": "simulated failure"})
    assert failed.status_code == 200, failed.text
    assert failed.json()["runtime_failures"] == 2
    assert failed.json()["status"] == "partial"
    row = run_row()
    assert row["model_counts"] == {"total": 4, "completed": 2, "failed": 1, "pending": 1}
    failed_row = next(m for m in row["models"] if m["key"] == ALL_KEYS[2])
    assert failed_row["state"] == "failed"

    last = import_model(ALL_KEYS[3])
    assert last.status_code == 200, last.text
    assert last.json()["status"] == "completed_with_failures"
    row = run_row()
    assert row["status"] == "completed_with_failures"
    assert row["model_counts"] == {"total": 4, "completed": 3, "failed": 1, "pending": 0}


def test_import_rejects_invalid_input_tokens(client):
    ws = default_ws(client)
    version_id = import_and_freeze(client, ws["id"])
    prepared = prepare_run(client, ws["id"], version_id, repeats=1)
    bundle = client.get(f"/api/remote/runs/{prepared['id']}/bundle?workspace_id={ws['id']}")
    manifest, questions = parse_bundle(bundle.text)
    bad = result_text(manifest, questions, bundle_sha=prepared["bundle_sha256"],
                      overrides={"input_tokens": -3})
    resp = client.post(f"/api/remote/runs/{prepared['id']}/import?workspace_id={ws['id']}",
                       json={"results_jsonl": bad})
    assert resp.status_code == 400
    assert "input_tokens" in resp.json()["detail"]
    rows = client.get(f"/api/experiments/{prepared['id']}/responses?workspace_id={ws['id']}").json()
    assert rows == []


def test_kaggle_notebook_structure_and_catalog_sync():
    import ast
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "remote" / "kaggle" / "nexora_remote_benchmark.ipynb"
    nb = json.loads(path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4 and nb["nbformat_minor"] >= 5
    cells = nb["cells"]
    assert len(cells) >= 10
    assert sum(1 for c in cells if c["cell_type"] == "markdown") >= 6
    code = ["".join(c["source"]) for c in cells if c["cell_type"] == "code"]
    assert len(code) == 5
    assert "%pip install" in code[0]
    parsed = []
    for cell in code:
        lines = ["pass" if ln.lstrip().startswith("%") else ln for ln in cell.splitlines()]
        parsed.append(ast.parse("\n".join(lines)))
    # Each code cell must compile (catches truncated/duplicated notebook edits).
    for tree in parsed:
        compile(tree, str(path), "exec")
    config_src = code[1]
    for key, entry in CATALOG_BY_KEY.items():
        assert f'"{key}"' in config_src
        assert entry["repo_id"] in config_src
        assert entry["revision"] in config_src
    assert "llama-3.2" not in config_src.lower() and "Llama-3.2" not in config_src
    joined = "\n".join(code)
    assert "trust_remote_code=False" in joined
    assert "trust_remote_code=True" not in joined
    assert RESULTS_SCHEMA in joined
    for token in ("input_tokens", "completion_tokens", "ttft_ms", "peak_gpu_mem_mb", "timeout_s",
                  "bundle_sha256", "model_revision", "hardware_scope", "snapshot_download",
                  "apply_chat_template", "empty_cache", "reset_peak_memory_stats"):
        assert token in joined, token
