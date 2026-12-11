"""Phase 2 acceptance tests: real-vs-mock evidence, deterministic marking, persistence, review.

Unit and API tests use scripted fake providers. The genuine llama.cpp run is a separate,
explicit acceptance step (scripts/run_smoke_acceptance.py); nothing here counts a mock as real.
"""
from __future__ import annotations

import time

import pytest
from sqlalchemy import select

from nexora_eval.providers.base import ChatProvider, GenerationResult, ProviderError, ProviderTimeout

CORRECT = {
    "BIO-01": "The cell membrane controls the movement of substances into and out of the cell and helps maintain the internal environment.",
    "MATH-01": "3x + 7 = 22\n3x = 15\nx = 5",
}


def wait_job(client, jid, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/api/jobs/{jid}").json()
        if j["status"] not in ("queued", "running"):
            return j
        time.sleep(0.05)
    raise TimeoutError(jid)


class FakeProvider(ChatProvider):
    capabilities = {"streaming": True, "cancellation": False, "json_mode": False, "token_counts": True, "seed": True}

    def __init__(self, label: str, responder, kind: str = "openai_compat") -> None:
        super().__init__(label)
        self.responder = responder
        self.kind = kind

    def chat(self, messages, params, timeout_s: float = 300.0, *, cancel=None, json_mode=False) -> GenerationResult:
        out = self.responder(messages)
        if isinstance(out, Exception):
            raise out
        return GenerationResult(text=out, ttft_ms=5.0, latency_ms=11.0, completion_tokens=20, prompt_tokens=30,
                                tokens_per_s=90.0, finish_reason="stop")


def _answer(msgs) -> str:
    u = msgs[-1]["content"]
    if "cell membrane" in u:
        return CORRECT["BIO-01"]
    if "3x + 7" in u:
        return CORRECT["MATH-01"]
    return "I do not know."


@pytest.fixture()
def runtime(monkeypatch):
    """Install a scripted provider in place of the real runtime (tests only)."""
    from nexora_eval.modellab import service as ms

    def install(responder=_answer, kind="openai_compat"):
        p = FakeProvider("scripted", responder, kind)
        monkeypatch.setattr(ms, "provider_for_model", lambda session, m, params, log_path=None, **kw: (p, 7.0))
        return p

    return install


def make_smoke(session, codes=("BIO-01", "MATH-01"), name="Smoke acceptance benchmark"):
    """Create + publish a small version of the reproducible smoke dataset."""
    from nexora_eval.benchmarks import service as svc
    from nexora_eval.dataset.service import review_question, save_manual_answer
    from nexora_eval.dataset.validation import content_hash
    from nexora_eval.evaluation import smoke_specs
    from nexora_eval.orm import Question

    suite = svc.create_suite(session, name, "test", purpose="formal", category="mixed")
    version = suite.versions[0]
    ids: dict[str, str] = {}
    for spec in smoke_specs.QUESTIONS:
        if spec["code"] not in codes:
            continue
        q = Question(origin="manual", question_number=spec["code"], question_text=spec["question"],
                     question_type="calculation" if spec.get("numeric") else "explanation", marks=20,
                     marks_source="manual", subject=spec["subject"], topic=spec["topic"], level="GCSE",
                     difficulty=spec["difficulty"], status="DRAFT", record_label="MANUAL_QUESTION",
                     auto_scorable=True, content_hash=content_hash(spec["question"]))
        session.add(q)
        session.flush()
        save_manual_answer(session, q.id, {
            "reference_answer": spec["reference"], "working": spec["reference"].replace("\n", " "),
            "numeric_answer": (spec.get("numeric") or {}).get("value"), "unit": (spec.get("numeric") or {}).get("unit"),
            "rubric_mode": "all",
            "rubric": [{"description": d, "marks": 5} for d in
                       ("Factual correctness", "Completeness", "Reasoning or working", "Instruction following")],
        })
        review_question(session, q.id, "approve", "test")
        ids[spec["code"]] = q.id
    assert svc.add_questions(session, version.id, list(ids.values()))["added"] == len(ids)
    for item in version.items:
        item.split = "validation"
    version.marking_rules = smoke_specs.build_marking_rules(ids)
    svc.publish(session, version.id)
    return suite, version, ids


def make_model(session, path, name="Fake real model", runtime="openai_compat", with_file=True, verify="metadata_ok"):
    from nexora_eval.orm import LLMModel, ModelFile

    m = LLMModel(name=name, source_type="local_import", runtime=runtime, file_format="gguf", quantization="Q4_K_M",
                 architecture="qwen2", parameter_count=494_000_000, version="v1", verification_status=verify)
    if with_file:
        path.write_bytes(b"x" * 1024)
        m.files.append(ModelFile(path=str(path), filename=path.name, size_bytes=1024, sha256="a" * 64, status="present"))
    session.add(m)
    session.flush()
    return m


def make_experiment(client, model_id, version_id, template_id, split="validation"):
    r = client.post("/api/experiments", json={
        "name": "Acceptance run", "model_ids": [model_id], "benchmark_version_ids": [version_id], "split": split,
        "prompt_template_id": template_id, "generation": {"temperature": 0.2, "max_tokens": 128, "n_ctx": 2048, "seed": 42},
        "repeats": 1, "timeout_s": 30,
    })
    assert r.status_code == 200, r.text
    return r.json()


def model_only_template(client):
    return next(t for t in client.get("/api/prompt-templates").json() if t["mode"] == "model_only")


# ------------------------------------------------------------------ marking
def test_deterministic_marker_dimensions():
    from nexora_eval.evaluation import smoke_marker, smoke_specs

    by_code = {q["code"]: q for q in smoke_specs.QUESTIONS}
    bio = by_code["BIO-01"]
    full = smoke_marker.grade(CORRECT["BIO-01"], bio)
    again = smoke_marker.grade(CORRECT["BIO-01"], bio)
    assert full.score == again.score == 20 and full.outcome == "correct"
    partial = smoke_marker.grade("The cell membrane controls what enters the cell.", bio)
    assert 0 < partial.score < 20 and partial.outcome == "partially_correct"
    assert partial.needs_human_review
    wrong = smoke_marker.grade("The cell membrane stores genetic material.", bio)
    assert wrong.factual <= 1
    math = by_code["MATH-01"]
    answer_only = smoke_marker.grade("x = 5", math, 20)
    with_working = smoke_marker.grade(CORRECT["MATH-01"], math, 20)
    assert answer_only.score < with_working.score
    assert answer_only.score < 20 and with_working.score == 20
    wordy = smoke_marker.grade("Photosynthesis makes food. It is good. This is a third sentence.", by_code["GEN-02"])
    assert wordy.instruction == 0 and "sentence_count_not_exactly_two" in wordy.raw["flags"]


# ------------------------------------------------------------------ model selection
def test_rejects_uninstalled_and_unusable_models(db_ready, tmp_path):
    from nexora_eval.db import session_scope
    from nexora_eval.evaluation import runner
    from nexora_eval.orm import PromptTemplate

    with session_scope() as s:
        _, version, _ = make_smoke(s)
        tpl = s.scalar(select(PromptTemplate).where(PromptTemplate.mode == "model_only"))
        no_file = make_model(s, None, "No file", with_file=False)
        unsupported = make_model(s, tmp_path / "bad.gguf", "Unsupported", verify="unsupported_format")
        base = {"name": "x", "benchmark_version_ids": [version.id], "split": "validation", "prompt_template_id": tpl.id,
                "generation": {"n_ctx": 2048}}
        for mid, word in ((no_file.id, "not installed"), (unsupported.id, "not usable")):
            with pytest.raises(runner.ExperimentError, match=word):
                runner.create_experiment(s, {**base, "model_ids": [mid]})


def test_rejects_missing_file_on_disk(db_ready, tmp_path):
    from nexora_eval.db import session_scope
    from nexora_eval.evaluation import runner
    from nexora_eval.orm import PromptTemplate

    with session_scope() as s:
        _, version, _ = make_smoke(s)
        tpl = s.scalar(select(PromptTemplate).where(PromptTemplate.mode == "model_only"))
        m = make_model(s, tmp_path / "gone.gguf", "Gone")
        (tmp_path / "gone.gguf").unlink()
        with pytest.raises(runner.ExperimentError, match="missing from disk"):
            runner.create_experiment(s, {"name": "x", "model_ids": [m.id], "benchmark_version_ids": [version.id],
                                         "split": "validation", "prompt_template_id": tpl.id, "generation": {"n_ctx": 2048}})


# ------------------------------------------------------------------ real vs mock
def test_real_runtime_marks_evidence_and_mock_never_does(client, data_dir, tmp_path, runtime):
    from nexora_eval.db import session_scope

    runtime(kind="openai_compat")
    with session_scope() as s:
        _, version, _ = make_smoke(s)
        model = make_model(s, tmp_path / "real.gguf")
        model_id = model.id
    exp = make_experiment(client, model_id, version.id, model_only_template(client)["id"])
    j = wait_job(client, exp["job_id"])
    assert j["status"] == "completed", j
    rows = client.get(f"/api/experiments/{exp['id']}/responses").json()
    assert len(rows) == 2 and all(r["real_inference"] for r in rows)
    assert all(r["inference_provider"] == "openai_compat" and r["started_at"] and r["finished_at"] for r in rows)
    assert all(r["review_status"] == "pending" and r["score"] == 20 for r in rows)
    summ = client.get(f"/api/experiments/{exp['id']}").json()
    assert summ["models"][0]["real_inference_responses"] == 2

    with session_scope() as s:
        mock = make_model(s, tmp_path / "mock.gguf", "Dry run", runtime="mock")
        mock_id = mock.id
    runtime(kind="mock")
    exp2 = make_experiment(client, mock_id, version.id, model_only_template(client)["id"])
    wait_job(client, exp2["job_id"])
    rows2 = client.get(f"/api/experiments/{exp2['id']}/responses").json()
    assert rows2 and not any(r["real_inference"] for r in rows2)
    assert client.get(f"/api/experiments/{exp2['id']}").json()["models"][0]["real_inference_responses"] == 0


def test_timeout_runtime_failure_and_malformed(client, data_dir, tmp_path, runtime):
    from nexora_eval.db import session_scope

    with session_scope() as s:
        _, version, _ = make_smoke(s)
        model = make_model(s, tmp_path / "real.gguf")
        model_id = model.id
    template_id = model_only_template(client)["id"]

    runtime(lambda msgs: ProviderTimeout("took too long"))
    exp = make_experiment(client, model_id, version.id, template_id)
    assert wait_job(client, exp["job_id"])["status"] == "completed"
    assert client.get(f"/api/experiments/{exp['id']}").json()["experiment"]["status"] == "completed_with_failures"
    rows = client.get(f"/api/experiments/{exp['id']}/responses").json()
    assert all(r["response_status"] == "timeout" and not r["real_inference"] for r in rows)

    runtime(lambda msgs: ProviderError("server exited"))
    exp = make_experiment(client, model_id, version.id, template_id)
    assert wait_job(client, exp["job_id"])["status"] == "completed"
    assert client.get(f"/api/experiments/{exp['id']}").json()["experiment"]["status"] == "completed_with_failures"
    assert all(r["response_status"] == "runtime_failure" and not r["real_inference"]
               for r in client.get(f"/api/experiments/{exp['id']}/responses").json())

    runtime(lambda msgs: "%%%% not a real answer %%%%")
    exp = make_experiment(client, model_id, version.id, template_id)
    assert wait_job(client, exp["job_id"])["status"] == "completed"
    rows = client.get(f"/api/experiments/{exp['id']}/responses").json()
    assert rows and all(r["response_status"] == "ok" and r["real_inference"] for r in rows)
    assert all(r["score"] is not None for r in rows)  # malformed text is marked, never crashes
    assert sum(1 for r in rows if r["score"] < 20) == len(rows)


# ------------------------------------------------------------------ persistence, recovery, resume
def test_persistence_survives_restart(data_dir, tmp_path, runtime):
    from fastapi.testclient import TestClient
    from nexora_eval.db import session_scope
    from nexora_eval.main import create_app

    runtime(kind="mock")
    headers = {"X-Nexora-Client": "1"}
    with TestClient(create_app(), headers=headers) as c1:
        with session_scope() as s:
            _, version, _ = make_smoke(s)
            model = make_model(s, tmp_path / "m.gguf", runtime="mock")
            model_id, version_id = model.id, version.id
        exp = make_experiment(c1, model_id, version_id, model_only_template(c1)["id"])
        wait_job(c1, exp["job_id"])
        exp_id = exp["id"]
    with TestClient(create_app(), headers=headers) as c2:
        summ = c2.get(f"/api/experiments/{exp_id}").json()
        assert summ["experiment"]["status"] == "completed"
        rows = c2.get(f"/api/experiments/{exp_id}/responses").json()
        assert len(rows) == 2 and all(r["score"] == 20 and not r["real_inference"] for r in rows)


def test_resume_fills_only_missing_and_never_duplicates(client, data_dir, tmp_path, runtime):
    from nexora_eval.db import session_scope
    from nexora_eval.orm import EvaluationResult, Experiment, ModelResponse, ExperimentModel

    runtime(kind="mock")
    with session_scope() as s:
        _, version, _ = make_smoke(s)
        model = make_model(s, tmp_path / "m.gguf", runtime="mock")
        model_id, version_id = model.id, version.id
    exp = make_experiment(client, model_id, version_id, model_only_template(client)["id"])
    wait_job(client, exp["job_id"])
    with session_scope() as s:
        em = s.scalar(select(ExperimentModel).where(ExperimentModel.model_id == model_id))
        victim = s.scalar(select(ModelResponse).where(ModelResponse.experiment_model_id == em.id))
        for ev in s.scalars(select(EvaluationResult).where(EvaluationResult.response_id == victim.id)):
            s.delete(ev)
        s.delete(victim)
        e = s.get(Experiment, exp["id"])
        e.status = "cancelled"
    jid = client.post(f"/api/experiments/{exp['id']}/start").json()["job_id"]
    assert wait_job(client, jid)["status"] == "completed"
    with session_scope() as s:
        resps = list(s.scalars(select(ModelResponse).where(ModelResponse.experiment_id == exp["id"])))
        assert len(resps) == 2
        assert len({(r.benchmark_question_id, r.repeat_index) for r in resps}) == 2


def test_interrupted_job_updates_experiment_status(db_ready):
    from nexora_eval import jobs
    from nexora_eval.db import session_scope, utcnow
    from nexora_eval.orm import Experiment, Job

    with session_scope() as s:
        e_int = Experiment(name="Interrupted", status="running")
        e_res = Experiment(name="Resumable", status="running")
        s.add_all([e_int, e_res])
        s.flush()
        s.add(Job(kind="experiments.run", params={"experiment_id": e_int.id}, status="running", resumable=False, attempts=1,
                  started_at=utcnow()))
        s.add(Job(kind="experiments.run", params={"experiment_id": e_res.id}, status="running", resumable=True, attempts=1,
                  started_at=utcnow()))
        int_id, res_id = e_int.id, e_res.id
    jobs.recover_interrupted_jobs()
    with session_scope() as s:
        e_int2, e_res2 = s.get(Experiment, int_id), s.get(Experiment, res_id)
        assert e_int2.status == "interrupted" and e_int2.job_id is None
        assert e_res2.status == "queued"


# ------------------------------------------------------------------ review, report, progress
def test_review_status_is_separate_from_score(client, data_dir, tmp_path, runtime):
    from nexora_eval.db import session_scope
    from nexora_eval.orm import EvaluationResult

    runtime(kind="mock")
    with session_scope() as s:
        _, version, _ = make_smoke(s)
        model = make_model(s, tmp_path / "m.gguf", runtime="mock")
        model_id, version_id = model.id, version.id
    exp = make_experiment(client, model_id, version_id, model_only_template(client)["id"])
    wait_job(client, exp["job_id"])
    row = client.get(f"/api/experiments/{exp['id']}/responses").json()[0]
    with session_scope() as s:
        before = len(list(s.scalars(select(EvaluationResult).where(EvaluationResult.response_id == row["response_id"]))))
    r = client.post(f"/api/responses/{row['response_id']}/review", json={"status": "accepted", "comment": "checked"})
    assert r.status_code == 200 and r.json()["review_status"] == "accepted"
    detail = client.get(f"/api/responses/{row['response_id']}").json()
    assert detail["response"]["review_status"] == "accepted" and detail["response"]["reviewed_at"]
    with session_scope() as s:
        after = len(list(s.scalars(select(EvaluationResult).where(EvaluationResult.response_id == row["response_id"]))))
        assert after == before  # review never creates or changes a score
    rows = client.get(f"/api/experiments/{exp['id']}/responses", params={"review_status": "accepted"}).json()
    assert [x["response_id"] for x in rows] == [row["response_id"]]
    assert client.post(f"/api/responses/{row['response_id']}/review", json={"status": "approved"}).status_code == 400
    assert client.get(f"/api/experiments/{exp['id']}").json()["models"][0]["review_status"] == {"accepted": 1, "pending": 1}


def test_report_builder_contains_evidence(client, data_dir, tmp_path, runtime):
    from nexora_eval.db import session_scope
    from nexora_eval.orm import Experiment
    from nexora_eval.reports.markdown import smoke_markdown

    runtime(kind="openai_compat")
    with session_scope() as s:
        _, version, _ = make_smoke(s)
        model = make_model(s, tmp_path / "real.gguf")
        model_id, version_id = model.id, version.id
    exp = make_experiment(client, model_id, version_id, model_only_template(client)["id"])
    wait_job(client, exp["job_id"])
    with session_scope() as s:
        md = smoke_markdown(s, s.get(Experiment, exp["id"]))
    for needle in ("Preliminary smoke test", "Model and runtime", "SHA-256", "Evaluation summary", "Overall score",
                   "BIO-01", "MATH-01", "Reference answer", "Marking explanation", "Human review", "Real inference: **yes**"):
        assert needle in md, needle
    assert "(not recorded)" not in md


def test_progress_totals_are_accurate(client, data_dir, tmp_path, runtime):
    runtime(kind="mock")
    from nexora_eval.db import session_scope

    with session_scope() as s:
        _, version, _ = make_smoke(s)
        model = make_model(s, tmp_path / "m.gguf", runtime="mock")
        model_id, version_id = model.id, version.id
    exp = make_experiment(client, model_id, version_id, model_only_template(client)["id"])
    j = wait_job(client, exp["job_id"])
    assert j["total"] == 2 and j["progress"] == 2 and j["status"] == "completed"
    assert client.get(f"/api/experiments/{exp['id']}").json()["experiment"]["status"] == "completed"
