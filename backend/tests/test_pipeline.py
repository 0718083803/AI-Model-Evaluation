"""End-to-end API test of the full workflow with scripted (mock) AI providers.

documents -> classification review -> exam question import -> AI-drafted reference answers ->
human approval -> benchmark (splits, publish/freeze) -> experiment with 2 models ->
deterministic + judge marking -> results, human adjudication, judge agreement, exports,
leaderboards, restart survival, immutability of history.
"""
from __future__ import annotations

import json
import re
import time

import pytest

EXAM_TXT = """ZIMSEC Biology Paper 1
November 2023
INSTRUCTIONS TO CANDIDATES
Answer all questions. Time: 1 hour
SECTION A
1. (a) Define the term osmosis. [2]
(b) Explain why plant cells do not burst when placed in water. [3]
2. Which gas is produced during photosynthesis?
A Carbon dioxide
B Oxygen
C Nitrogen
D Methane
3. A magnifying glass produces an image 40 mm long of an object 8 mm long. Calculate the magnification. [2]
4. Study Figure 4.1 which shows a leaf.
(a) Name the part labelled X. [1]
"""

NOTES_TXT = "Form 3 Biology Notes\nOsmosis is the movement of water molecules from a dilute solution to a concentrated solution through a partially permeable membrane.\n" * 5


def wait_job(client, jid, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/api/jobs/{jid}").json()
        if j["status"] not in ("queued", "running"):
            return j
        time.sleep(0.1)
    raise TimeoutError(jid)


def reference_responder(msgs):
    u = msgs[-1]["content"]
    marks = float(re.search(r"\(([\d.]+) marks\)", u).group(1)) if re.search(r"\(([\d.]+) marks\)", u) else 1
    if "osmosis" in u.lower() and "define" in u.lower():
        return json.dumps({"reference_answer": "Movement of water from dilute to concentrated solution through a partially permeable membrane.",
                           "rubric_mode": "all", "rubric": [{"description": "water movement dilute to concentrated", "marks": 1},
                                                            {"description": "partially permeable membrane", "marks": 1}]})
    if "Which gas" in u:
        return json.dumps({"reference_answer": "Oxygen", "correct_option": "B", "rubric": []})
    if "magnification" in u.lower():
        return "```json\n" + json.dumps({"reference_answer": "Magnification = 40/8 = 5", "numeric_answer": 5, "unit": None,
                                         "rubric": [{"description": "formula", "marks": 1}, {"description": "answer 5", "marks": 1}]}) + "\n```"
    if "Figure 4.1" in u:
        return json.dumps({"reference_answer": "", "uncertain": True, "uncertainty_reason": "figure not provided", "rubric": []})
    return json.dumps({"reference_answer": "Cell wall resists the pressure (turgor).", "rubric_mode": "pool",
                       "rubric": [{"description": "cell wall", "marks": 1}, {"description": "turgor pressure", "marks": 1},
                                  {"description": "vacuole fills", "marks": 1}, {"description": "rigid/strong wall", "marks": 1}]})


def model_a(msgs):  # a "good" candidate
    u = msgs[-1]["content"]
    if "Which gas" in u:
        return "Plants release oxygen.\nFinal answer: B"
    if "magnification" in u.lower():
        return "M = 40/8\nFinal answer: 5"
    return "Osmosis is the movement of water through a partially permeable membrane from dilute to concentrated."


def model_b(msgs):  # a weaker candidate
    u = msgs[-1]["content"]
    if "Which gas" in u:
        return "Final answer: A"
    if "magnification" in u.lower():
        return "Final answer: 0.2"
    return ""


def judge_responder(msgs):
    u = msgs[-1]["content"]
    assert "Candidate-" not in u and "Model A" not in u  # blinded
    cand = u.split("<<<CANDIDATE", 1)[1].split("CANDIDATE>>>", 1)[0]
    mx = float(re.search(r"Maximum marks:\s*([\d.]+)", u).group(1))
    good = "partially permeable" in cand
    crit = re.findall(r"\[(c\d+)\]", u)
    awarded = [{"criterion_id": c, "awarded": 1 if good else 0} for c in crit]
    score = min(sum(a["awarded"] for a in awarded), mx)
    return json.dumps({"criteria": awarded, "score_awarded": score, "max_marks": mx, "explanation": "scripted",
                       "dimension_scores": {"correctness": score / mx, "explanation": 0.8 if good else 0.1, "clarity": 0.9},
                       "uncertain": False, "confidence": 0.8})


@pytest.fixture()
def scripted(monkeypatch):
    from eval_lab.providers import registry
    from eval_lab.providers.mock import MockProvider

    def fake_build(cfg):
        return MockProvider(cfg.name, {"ref": reference_responder, "judge": judge_responder, "judge2": judge_responder}[cfg.name])

    monkeypatch.setattr(registry, "build_provider", fake_build)
    import eval_lab.evaluation.runner as runner
    monkeypatch.setattr(runner, "build_provider", fake_build)

    from eval_lab.modellab import service as ms

    orig = ms.provider_for_model

    def fake_pfm(session, m, params, log_path=None, **kw):
        if m.runtime == "mock":
            return MockProvider(m.name, model_a if "A" in m.name else model_b), 12.0
        return orig(session, m, params, log_path, **kw)

    monkeypatch.setattr(ms, "provider_for_model", fake_pfm)


def test_full_pipeline(client, tmp_path, scripted):
    lib = tmp_path / "library"
    (lib / "sub").mkdir(parents=True)
    exam = lib / "Biology_Paper_1_2023.txt"
    exam.write_text(EXAM_TXT)
    notes = lib / "sub" / "Form3_Biology_Notes.txt"
    notes.write_text(NOTES_TXT)
    before = {p: p.read_bytes() for p in (exam, notes)}

    # ---------------- documents (scanning requires an explicitly permitted root)
    permitted = client.post("/api/documents/roots", json={"root": str(lib)})
    assert permitted.status_code == 200, permitted.text
    jid = client.post("/api/documents/scan", json={"root": str(lib)}).json()["job_id"]
    assert wait_job(client, jid)["status"] == "completed"
    docs = {d["filename"]: d for d in client.get("/api/documents").json()}
    assert set(docs) == {"Biology_Paper_1_2023.txt", "Form3_Biology_Notes.txt"}
    ed = docs["Biology_Paper_1_2023.txt"]
    assert ed["classification"]["doc_type"] == "exam_paper" and ed["classification"]["subject"] == "Biology"
    assert ed["provenance"]["permission_status"] == "UNKNOWN" and ed["review_status"] == "pending"
    # manual correction + approval
    r = client.put(f"/api/documents/{ed['id']}/classification", json={"doc_type": "exam_paper", "subject": "Biology", "level": "Form 3", "exam_year": 2023})
    assert r.json()["classification"]["method"] == "manual"
    client.post(f"/api/documents/{ed['id']}/review", json={"decision": "approve"})
    nd = docs["Form3_Biology_Notes.txt"]
    client.post(f"/api/documents/{nd['id']}/review", json={"decision": "approve"})

    # ---------------- exam import: permission UNKNOWN blocks benchmark-question creation
    r = client.post("/api/questions/import-exam", json={"document_id": ed["id"]})
    assert r.status_code == 400 and "unknown" in r.json()["detail"].lower()
    # public availability is not permission
    client.put(f"/api/documents/{ed['id']}/provenance", json={"permission_status": "PUBLIC_DOWNLOAD_ONLY"})
    assert client.post("/api/questions/import-exam", json={"document_id": ed["id"]}).status_code == 400
    # granted, but only explicitly granted uses are allowed
    client.put(f"/api/documents/{ed['id']}/provenance", json={"permission_status": "PERMISSION_GRANTED"})
    assert client.post("/api/questions/import-exam", json={"document_id": ed["id"]}).status_code == 400
    client.put(f"/api/documents/{ed['id']}/provenance", json={"permission_status": "PERMISSION_GRANTED", "extraction_permitted": True})
    res = client.post("/api/questions/import-exam", json={"document_id": ed["id"]}).json()
    assert res["created"] == 5, res  # Q4's first line is a shared stem, not a question
    again = client.post("/api/questions/import-exam", json={"document_id": ed["id"]}).json()
    assert again["created"] == 0  # idempotent
    qs = client.get("/api/questions", params={"document_id": ed["id"]}).json()["items"]
    assert all(q["record_label"] == "SOURCE_EXAM_QUESTION" for q in qs)
    assert all(q["status"] == "PENDING_REVIEW" for q in qs)
    by_text = {q["question_text"][:25]: q for q in qs}

    # ---------------- providers (external judge requires opt-in + doc permission)
    ref = client.post("/api/providers", json={"name": "ref", "kind": "openai_compat", "base_url": "http://127.0.0.1:9/v1", "model_name": "ref-model"}).json()
    assert ref["is_external"] is False
    judge_p = client.post("/api/providers", json={"name": "judge", "kind": "openai_compat", "base_url": "https://api.example.com/v1",
                                                  "model_name": "big-judge", "api_key": "sk-secret-value-123456"}).json()
    assert judge_p["is_external"] is True and judge_p["api_key_configured"] is True
    assert "sk-secret" not in json.dumps(client.get("/api/providers").json())
    client.put("/api/settings", json={"reference_provider_id": ref["id"], "judge_provider_id": judge_p["id"]})

    jid = client.post("/api/questions/generate-references", json={"question_ids": [q["id"] for q in qs]}).json()["job_id"]
    j = wait_job(client, jid)
    # the figure question is never answered without its diagram: it is blocked and flagged instead
    assert j["status"] == "completed" and j["result"]["drafted"] == 4 and j["result"]["blocked"] == 1, j
    fig = next(q for q in qs if "Name the part" in q["question_text"])
    fig_d = client.get(f"/api/questions/{fig['id']}").json()
    assert "NEEDS_SOURCE_VISUAL_REVIEW" in fig_d["flags"] and fig_d["has_diagram"] and not fig_d["answers"]

    # approval: generated answers are never official; diagram question cannot pass validation
    approved = []
    for q in qs:
        if q["id"] == fig["id"]:
            r = client.post(f"/api/questions/{q['id']}/review", json={"decision": "approve"})
            assert r.status_code == 400  # empty answer/rubric -> validation errors
            client.post(f"/api/questions/{q['id']}/review", json={"decision": "reject", "comment": "needs figure"})
            continue
        d = client.get(f"/api/questions/{q['id']}").json()
        assert d["answers"][0]["is_official"] is False and d["answers"][0]["source"] == "generated"
        if d["question_type"] == "multiple_choice":
            assert d["answers"][0]["correct_option"] == "B"
            assert d["marks"] is None  # not printed -> never invented
            assert client.post(f"/api/questions/{q['id']}/review", json={"decision": "approve"}).status_code == 400
            client.patch(f"/api/questions/{q['id']}", json={"marks": 1})  # reviewer sets the mark
        if "magnifying" in d["question_text"]:
            assert d["question_type"] == "calculation"
        r = client.post(f"/api/questions/{q['id']}/review", json={"decision": "approve"})
        assert r.status_code == 200, (q["question_text"], r.json())
        approved.append(q["id"])
    assert len(approved) == 4
    assert client.post("/api/questions/bulk-review", json={"question_ids": approved, "decision": "approve"}).status_code == 400

    # ---------------- benchmark
    suite = client.post("/api/benchmarks", json={"name": "ZIMSEC Biology Benchmark", "description": "test"}).json()
    vid = suite["versions"][0]["id"]
    add = client.post(f"/api/benchmarks/versions/{vid}/questions", json={"question_ids": approved + [fig["id"]]}).json()
    assert add["added"] == 4 and len(add["rejected"]) == 1
    assert client.post(f"/api/benchmarks/versions/{vid}/publish").status_code == 400  # splits first
    sp1 = client.post(f"/api/benchmarks/versions/{vid}/splits", json={"seed": 7, "dev": 0.2, "validation": 0, "test": 0.8}).json()
    sp2 = client.post(f"/api/benchmarks/versions/{vid}/splits", json={"seed": 7, "dev": 0.2, "validation": 0, "test": 0.8}).json()
    assert sp1 == sp2 and sp1.get("test") == 3 and sp1.get("dev") == 1
    pub = client.post(f"/api/benchmarks/versions/{vid}/publish").json()
    assert pub["questions"] == 4
    assert client.post(f"/api/benchmarks/versions/{vid}/questions", json={"question_ids": approved}).status_code == 400  # frozen
    view = client.get(f"/api/benchmarks/versions/{vid}").json()
    hidden = [i for i in view["items"] if i["split"] == "test"]
    assert all(i["question_text"] == "[hidden test question]" and i["answer"] is None for i in hidden)

    # ---------------- models (dry-run placeholders scripted as two candidates)
    ma = client.post("/api/models/register-remote", json={"runtime": "mock", "name": "Model A", "remote_model_name": "a"}).json()
    mb = client.post("/api/models/register-remote", json={"runtime": "mock", "name": "Model B", "remote_model_name": "b"}).json()
    tpl = next(t for t in client.get("/api/prompt-templates").json() if t["mode"] == "model_only")

    # judge is external, but external AI is disabled -> subjective answers must stay pending (not scored)
    exp = client.post("/api/experiments", json={"name": "Comparison", "model_ids": [ma["id"], mb["id"]], "benchmark_version_ids": [vid],
                                               "split": "all", "prompt_template_id": tpl["id"], "repeats": 2}).json()
    j = wait_job(client, exp["job_id"], 90)
    assert j["status"] == "completed", j
    summ = client.get(f"/api/experiments/{exp['id']}").json()
    a = next(m for m in summ["models"] if m["model_name"] == "Model A")
    b = next(m for m in summ["models"] if m["model_name"] == "Model B")
    assert a["academic"]["n_responses"] == 8
    assert a["academic"]["outcomes"].get("pending_review") == 4  # 2 subjective Qs x 2 repeats, not sent to external judge
    assert a["academic"]["score_pct"] == 100.0 and b["academic"]["score_pct"] == 0.0
    assert b["academic"]["outcomes"].get("unanswered") == 4
    rows = client.get(f"/api/experiments/{exp['id']}/responses").json()
    pend = [r for r in rows if r["outcome"] == "pending_review"]
    assert pend and all("external" in (client.get(f"/api/responses/{r['response_id']}").json()["evaluations"][-1]["explanation"] or "").lower() for r in pend)

    # ---------------- enable external + mark source doc permitted -> rejudge
    client.put("/api/settings", json={"external_ai_enabled": True})
    client.put(f"/api/documents/{ed['id']}/provenance", json={"permission_status": "PERMISSION_GRANTED", "extraction_permitted": True,
                                                              "external_processing_permitted": True})
    jid = client.post(f"/api/experiments/{exp['id']}/rejudge", json={}).json()["job_id"]
    assert wait_job(client, jid)["status"] == "completed"
    summ = client.get(f"/api/experiments/{exp['id']}").json()
    a = next(m for m in summ["models"] if m["model_name"] == "Model A")
    assert a["academic"]["outcomes"].get("pending_review") is None
    assert a["academic"]["n_scored"] == 8 and a["academic"]["weighted_composite"] is not None
    assert a["consistency"]["repeated_questions"] == 4 and a["consistency"]["outcome_agreement"] == 1.0
    assert a["by_subject"]["Biology"]["n"] == 8
    assert a["deployment"]["load_time_ms"] == 12.0

    # ---------------- human adjudication & judge agreement
    rows = client.get(f"/api/experiments/{exp['id']}/responses", params={"reveal_hidden": True}).json()
    judged = [r for r in rows if r["method"] == "judge"]
    r0 = judged[0]
    assert client.post(f"/api/responses/{r0['response_id']}/human-mark", json={"score": 99}).status_code == 400
    client.post(f"/api/responses/{r0['response_id']}/human-mark", json={"score": 0, "comment": "disagree"})
    rows2 = client.get(f"/api/experiments/{exp['id']}/responses", params={"reveal_hidden": True}).json()
    assert next(r for r in rows2 if r["response_id"] == r0["response_id"])["method"] == "human"
    ag = client.get("/api/judge/agreement").json()
    assert ag["pairs"] == 1

    # ---------------- exports & leaderboard
    csv = client.get(f"/api/experiments/{exp['id']}/export.csv").text
    assert csv.startswith("response_id") and "[hidden test question]" in csv
    html = client.get(f"/api/experiments/{exp['id']}/export.html").text
    assert "Deployment metrics" in html and "dry-run" in html
    js = client.get(f"/api/experiments/{exp['id']}/export.json").json()
    assert len(js["responses"]) == 16
    lb = client.get("/api/leaderboards/overall").json()
    assert all(not g["ranked"] for g in lb["groups"])  # dry-run models are never ranked

    # ---------------- history is immutable: edit question after publish
    client.patch(f"/api/questions/{approved[0]}", json={"question_text": "Completely different text for osmosis definition?"})
    view2 = client.get(f"/api/benchmarks/versions/{vid}", params={"reveal_hidden": True}).json()
    assert all("Completely different" not in (i["question_text"] or "") for i in view2["items"])
    nv = client.post(f"/api/benchmarks/{suite['id']}/versions", json={}).json()
    assert nv["version"] == 2 and nv["status"] == "draft"

    # originals untouched
    assert all(p.read_bytes() == b for p, b in before.items())

    # retrieval mode: notes are approved learning material, exam paper is excluded
    from eval_lab.db import session_scope
    from eval_lab.evaluation.retrieval import Retriever

    with session_scope() as s:
        hits = Retriever.build(s, "Biology").search("define osmosis")
        assert hits and all(h.doc_id == nd["id"] for h in hits)


def test_restart_recovery(db_ready):
    from eval_lab import jobs
    from eval_lab.db import session_scope
    from eval_lab.orm import Job

    with session_scope() as s:
        s.add(Job(id="job_resumable", kind="documents.reprocess", status="running", resumable=True, params={"document_ids": []}))
        s.add(Job(id="job_oneshot", kind="dataset.generate_references", status="running", resumable=False, params={}))
    assert jobs.recover_interrupted_jobs() == {"requeued": 1, "interrupted": 1}
    jobs.runner.start()
    j = jobs.wait_for("job_resumable", 10)
    assert j.status == "completed"
    with session_scope() as s:
        assert s.get(Job, "job_oneshot").status == "interrupted"


def test_job_cancellation(db_ready):
    from eval_lab import jobs

    @jobs.handler("test.slow")
    def slow(ctx):
        for i in range(100):
            ctx.check_cancelled()
            time.sleep(0.05)
        return {}

    jobs.runner.start()
    jid = jobs.submit("test.slow", {})
    time.sleep(0.4)
    assert jobs.request_cancel(jid)
    assert jobs.wait_for(jid, 10).status == "cancelled"
