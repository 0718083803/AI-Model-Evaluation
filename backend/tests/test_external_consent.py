"""Phase 4 regression tests: per-run consent before content is sent to external AI.

Covers dataset experiments, benchmark experiments and the single-model test path.
The global external-AI switch stays authoritative: with it off nothing is transmitted,
so no consent is demanded; with it on, an external target requires consent recorded on
that specific experiment.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_acceptance import make_smoke  # noqa: E402
from test_platform import default_ws, import_csv  # noqa: E402

CSV_TEXT = ("id,question,answer,category,difficulty\n"
            "1,What is 2+2?,4,arithmetic,easy\n"
            "2,Capital of Zimbabwe?,Harare,geography,easy\n")

BASE_URL = "https://api.example.invalid/v1"


def external_model(client, name="Remote external model"):
    p = client.post("/api/providers", json={
        "name": f"Provider {name}", "kind": "openai_compat", "base_url": BASE_URL, "model_name": "remote-x",
    })
    assert p.status_code == 200, p.text
    provider = p.json()
    assert provider["is_external"] is True
    m = client.post("/api/models/register-remote", json={
        "runtime": "openai_compat", "name": name, "remote_model_name": "remote-x",
        "provider_config_id": provider["id"],
    })
    assert m.status_code == 200, m.text
    model = m.json()
    assert model["is_external"] is True and model["provider_base_url"] == BASE_URL
    return provider, model


def frozen_dataset(client):
    ws = default_ws(client)
    imported = import_csv(client, ws["id"], CSV_TEXT, name="Consent dataset")
    frozen = client.post(f"/api/dataset-versions/{imported['version_id']}/freeze?workspace_id={ws['id']}")
    assert frozen.status_code == 200, frozen.text
    return ws, imported["version_id"]


def experiment_config(exp_id):
    from eval_lab.db import session_scope
    from eval_lab.orm import Experiment

    with session_scope() as s:
        return dict(s.get(Experiment, exp_id).config)


def dataset_body(ws, version_id, model_id, **extra):
    return {"name": "Consent run", "workspace_id": ws["id"], "dataset_version_id": version_id,
            "model_ids": [model_id], "split": "all", "repeats": 1, "start": False, **extra}


def test_dataset_experiment_requires_consent_only_when_external_ai_is_on(client):
    ws, version_id = frozen_dataset(client)
    _, model = external_model(client)

    # Switch off: nothing can leave, so creation is allowed and the snapshot records the target.
    created = client.post("/api/experiments", json=dataset_body(ws, version_id, model["id"]))
    assert created.status_code == 200, created.text
    legacy_id = created.json()["id"]
    cfg = experiment_config(legacy_id)
    assert cfg["external_consent"] is False
    assert cfg["external_processing"]["providers"][0]["base_url"] == BASE_URL

    # Enabling the switch makes this run transmittable; without recorded consent it is rejected.
    client.put("/api/settings", json={"external_ai_enabled": True})
    blocked = client.post("/api/experiments", json=dataset_body(ws, version_id, model["id"]))
    assert blocked.status_code == 400
    assert "api.example.invalid" in blocked.json()["detail"]
    assert "external_consent=true" in blocked.json()["detail"]

    # A run created while the switch was off cannot be started once external AI is enabled.
    start = client.post(f"/api/experiments/{legacy_id}/start")
    assert start.status_code == 400
    assert "recorded consent" in start.json()["detail"]

    # Consent recorded on one run is not reused by a later unrelated run.
    consented = client.post("/api/experiments", json=dataset_body(ws, version_id, model["id"], external_consent=True))
    assert consented.status_code == 200, consented.text
    cfg = experiment_config(consented.json()["id"])
    assert cfg["external_consent"] is True and cfg["external_processing"]["providers"]
    later = client.post("/api/experiments", json=dataset_body(ws, version_id, model["id"]))
    assert later.status_code == 400


def test_model_test_prompt_requires_consent(client, monkeypatch):
    _, model = external_model(client, name="External test model")

    disabled = client.post(f"/api/models/{model['id']}/test", json={"prompt": "hello"})
    assert disabled.status_code == 400
    assert "disabled" in disabled.json()["detail"]

    client.put("/api/settings", json={"external_ai_enabled": True})
    blocked = client.post(f"/api/models/{model['id']}/test", json={"prompt": "hello"})
    assert blocked.status_code == 400
    assert "per-run consent" in blocked.json()["detail"] and "api.example.invalid" in blocked.json()["detail"]

    calls = []

    def fake_test_prompt(session, model_id, prompt, params):
        calls.append((model_id, prompt))
        return {"ok": True, "text": "stub answer", "ttft_ms": 1.0, "latency_ms": 2.0, "tokens": 2,
                "tokens_per_s": 1.0, "token_count_method": "estimate", "peak_rss_mb": 0.0, "load_time_ms": None}

    monkeypatch.setattr("eval_lab.api.models.svc.test_prompt", fake_test_prompt)
    ok = client.post(f"/api/models/{model['id']}/test", json={"prompt": "hello", "external_consent": True})
    assert ok.status_code == 200, ok.text
    assert ok.json()["text"] == "stub answer"
    assert calls == [(model["id"], "hello")]


def test_benchmark_experiment_requires_per_run_consent(client):
    from eval_lab.db import session_scope

    with session_scope() as s:
        _, version, _ = make_smoke(s, codes=("BIO-01",), name="Consent benchmark")
        version_id = version.id
    tpl = next(t for t in client.get("/api/prompt-templates").json() if t["mode"] == "model_only")
    _, model = external_model(client, name="External benchmark model")

    body = {"name": "Benchmark consent run", "model_ids": [model["id"]], "benchmark_version_ids": [version_id],
            "split": "validation", "prompt_template_id": tpl["id"], "start": False}

    # Switch off: creation allowed, recorded without consent.
    client.put("/api/settings", json={"external_ai_enabled": False})
    created = client.post("/api/experiments", json=body)
    assert created.status_code == 200, created.text
    exp_id = created.json()["id"]
    cfg = experiment_config(exp_id)
    assert cfg["external_consent"] is False and cfg["external_processing"]["providers"]

    # Switch on: creation without consent rejected, and the existing run cannot start.
    client.put("/api/settings", json={"external_ai_enabled": True})
    blocked = client.post("/api/experiments", json=body)
    assert blocked.status_code == 400
    assert "external_consent=true" in blocked.json()["detail"]
    start = client.post(f"/api/experiments/{exp_id}/start")
    assert start.status_code == 400 and "recorded consent" in start.json()["detail"]

    consented = client.post("/api/experiments", json={**body, "external_consent": True})
    assert consented.status_code == 200, consented.text
    cfg = experiment_config(consented.json()["id"])
    assert cfg["external_consent"] is True
    assert any(p["role"] == "model" and p["base_url"] == BASE_URL for p in cfg["external_processing"]["providers"])
