"""Free local model integration: deterministic tests with mock models (no real model is run here).

Real local inference with the downloaded Qwen model is exercised separately by
scripts/real_inference_check.py, and its results are reported separately in the docs.
"""
from __future__ import annotations

import hashlib
import http.server
import json
import threading
import time

import httpx
import pytest

ORIGINAL_PASSAGE_P1 = (
    "Unit 3 Water in living things\n\n"
    "Every living cell needs water. Water dissolves many substances, so it carries food and waste around the body. "
    "Plants take in water through their root hairs and move it up the stem in xylem vessels. "
    "When water evaporates from the leaves the process is called transpiration, and it cools the plant.\n\n"
    "Transpiration is faster on hot, dry and windy days because water vapour moves away from the leaf more quickly. "
    "It is slower when the air is humid."
)
ORIGINAL_PASSAGE_P2 = (
    "Unit 4 Energy from food\n\n"
    "Food gives the body energy. Carbohydrates such as starch and sugar are the main energy foods. "
    "Fats store twice as much energy per gram as carbohydrates. A balanced diet contains carbohydrates, proteins, fats, "
    "vitamins, minerals, fibre and water in the right amounts."
)


# ------------------------------------------------------------------ helpers
def _doc(session, *, status="ORIGINAL_USER_CREATED", doc_type="textbook", pages=(ORIGINAL_PASSAGE_P1, ORIGINAL_PASSAGE_P2),
         adaptation=None, extraction=None, name="notes.txt"):
    from nexora_eval.orm import Document, DocumentClassification, DocumentProvenance, ExtractedPage

    d = Document(path=f"C:/fake/{name}-{time.time_ns()}", library_root="C:/fake", filename=name, ext=".txt", size_bytes=10,
                 sha256=hashlib.sha256(name.encode()).hexdigest(), mtime=0.0, page_count=len(pages), extraction_status="extracted",
                 review_status="approved")
    session.add(d)
    session.flush()
    session.add(DocumentProvenance(document_id=d.id, permission_status=status, adaptation_permitted=adaptation,
                                   extraction_permitted=extraction))
    session.add(DocumentClassification(document_id=d.id, doc_type=doc_type, subject="Biology", level="Form 2", method="manual",
                                       exam_board="ZIMSEC" if doc_type == "exam_paper" else None,
                                       paper_number="2" if doc_type == "exam_paper" else None))
    for i, t in enumerate(pages, 1):
        session.add(ExtractedPage(document_id=d.id, page_number=i, text=t, char_count=len(t), method="text"))
    session.flush()
    return d.id


def _mock_model(session, name="Mock Generator"):
    from nexora_eval.orm import LLMModel

    m = LLMModel(name=name, source_type="mock", runtime="mock", file_format="remote", verification_status="test_prompt_ok")
    session.add(m)
    session.flush()
    return m.id


def _register(model_id, responder):
    from nexora_eval.dataset import batches
    from nexora_eval.providers.mock import MockProvider

    batches.PROVIDER_OVERRIDES[model_id] = MockProvider("scripted", responder)


@pytest.fixture()
def gen(db_ready):
    from nexora_eval.dataset import batches

    batches.PROVIDER_OVERRIDES.clear()
    yield db_ready
    batches.PROVIDER_OVERRIDES.clear()


def _run(batch_id, retry_failed=False):
    from nexora_eval.dataset.batches import _job_batch_run
    from nexora_eval.jobs import JobContext

    return _job_batch_run(JobContext(job_id="job_test_none", params={"batch_id": batch_id, "retry_failed": retry_failed}))


def good_textbook_responder(msgs):
    u = msgs[-1]["content"]
    if "Water in living things" in u or "transpiration" in u.lower():
        return json.dumps({"questions": [
            {"question_text": "Explain why a plant loses water faster on a hot, windy day than on a humid day.",
             "question_type": "explanation", "difficulty": "medium", "marks": 2, "topic": "Water in living things",
             "subtopic": "Transpiration", "reference_answer": "Hot, windy air carries water vapour away from the leaf quickly, "
             "so transpiration is faster; humid air slows the loss of water vapour from the leaf.",
             "rubric": [{"description": "wind/heat removes water vapour quickly", "marks": 1},
                        {"description": "humid air slows transpiration", "marks": 1}],
             "learning_objective": "ZIMSEC 4.2.1 (invented)", "uncertain": False},
            {"question_text": "Which vessels carry water up the stem of a plant?", "question_type": "multiple_choice",
             "options": {"A": "Phloem", "B": "Xylem", "C": "Root hairs", "D": "Stomata"}, "correct_option": "B",
             "difficulty": "easy", "marks": 1, "reference_answer": "Xylem", "rubric": [], "uncertain": False},
        ]})
    return json.dumps({"questions": [
        {"question_text": "State which nutrient stores the most energy per gram and compare it with carbohydrates.",
         "question_type": "short_answer", "difficulty": "easy", "marks": 2, "reference_answer": "Fats store twice as much energy per gram as carbohydrates.",
         "rubric": [{"description": "fats", "marks": 1}, {"description": "twice as much as carbohydrates", "marks": 1}], "uncertain": True}]})


# ------------------------------------------------------------------ passages & permissions
def test_passages_keep_page_refs_and_chapter_boundaries():
    from nexora_eval.dataset.batches import plan_passages

    ps = plan_passages([(1, ORIGINAL_PASSAGE_P1), (2, ORIGINAL_PASSAGE_P2)], 2000)
    assert len(ps) == 2  # two units are never merged even though they would fit together
    assert ps[0]["chapter"].startswith("Unit 3") and ps[1]["chapter"].startswith("Unit 4")
    assert ps[0]["pages"] == [1] and ps[0]["passage_ref"].startswith("p.1")
    small = plan_passages([(5, ORIGINAL_PASSAGE_P1)], 250)
    assert len(small) >= 2 and all(len(p["text"]) <= 250 for p in small) and all(p["pages"] == [5] for p in small)


@pytest.mark.parametrize("status,adapt,allowed", [
    ("UNKNOWN", None, False), ("PERMISSION_PENDING", None, False), ("PUBLIC_DOWNLOAD_ONLY", None, False),
    ("RESTRICTED", None, False), ("PERMISSION_GRANTED", None, False), ("PERMISSION_GRANTED", True, True),
    ("ORIGINAL_USER_CREATED", None, True), ("ORIGINAL_USER_CREATED", False, False), ("PUBLIC_DOMAIN", None, True),
])
def test_permission_gate(gen, status, adapt, allowed):
    from nexora_eval.dataset import batches
    from nexora_eval.db import session_scope
    from nexora_eval.orm import DocumentProvenance

    with session_scope() as s:
        did = _doc(s, status=status, adaptation=adapt)
        mid = _mock_model(s)
        before = s.query(DocumentProvenance).filter_by(document_id=did).one().permission_status
        if allowed:
            b = batches.create_textbook_batch(s, {"document_id": did, "settings": {"model_id": mid}})
            assert b.chunks
        else:
            with pytest.raises(PermissionError):
                batches.create_textbook_batch(s, {"document_id": did, "settings": {"model_id": mid}})
        # the permission record is never changed by processing
        assert s.query(DocumentProvenance).filter_by(document_id=did).one().permission_status == before


# ------------------------------------------------------------------ textbook workflow
def test_textbook_generation_metadata_and_labels(gen):
    from nexora_eval.dataset import batches
    from nexora_eval.db import session_scope
    from nexora_eval.orm import GenerationBatch, Question
    from nexora_eval.dataset.validation import latest_answer, latest_rubric

    with session_scope() as s:
        did = _doc(s)
        mid = _mock_model(s)
        b = batches.create_textbook_batch(s, {"document_id": did, "subject": "Biology", "form": "Form 2",
                                              "settings": {"model_id": mid, "questions_per_passage": 2, "temperature": 0.2}})
        bid = b.id
    _register(mid, good_textbook_responder)
    out = _run(bid)
    assert out["status"] == "completed" and out["questions_created"] == 3, out
    with session_scope() as s:
        qs = s.query(Question).filter_by(generation_batch_id=bid).all()
        assert len(qs) == 3
        for q in qs:
            assert q.record_label == "SYNTHETIC_BENCHMARK_QUESTION" and q.origin == "textbook_generated"
            assert q.source_document_id == did and q.source_pages in ([1], [2])
            assert q.generation_model_id == mid and q.prompt_version == "tb-gen-v3"
            assert q.generation_config["settings"]["temperature"] == 0.2 and q.generation_config["chunk"]["passage_ref"]
            assert q.learning_objective is None and q.objective_verified is False  # never invented
            assert q.verification_status == "unverified" and q.status == "PENDING_REVIEW" and q.content_hash
            assert q.subject == "Biology" and q.form == "Form 2" and q.difficulty in ("easy", "medium", "hard")
            assert latest_answer(s, q.id) is not None
        mcq = next(q for q in qs if q.question_type == "multiple_choice")
        assert latest_answer(s, mcq.id).correct_option == "B"
        expl = next(q for q in qs if q.question_type == "explanation")
        assert expl.subtopic == "Transpiration" and latest_rubric(s, expl.id).total_marks == 2
        assert any("ANSWER_UNCERTAIN" in q.flags for q in qs)
        bb = s.get(GenerationBatch, bid)
        assert all(c.metrics.get("json_valid") for c in bb.chunks)
        assert bb.config["settings"]["model_id"] == mid and bb.config["prompt_version"] == "tb-gen-v3"


def test_malformed_json_and_retry_failed_only(gen):
    from nexora_eval.dataset import batches
    from nexora_eval.db import session_scope
    from nexora_eval.orm import GenerationBatch, Question

    calls = {"n": 0}

    def flaky(msgs):
        calls["n"] += 1
        if "Energy from food" in msgs[-1]["content"] and calls["n"] <= 2:
            return "Sure! Here are some questions: {not json"
        return good_textbook_responder(msgs)

    with session_scope() as s:
        did = _doc(s)
        mid = _mock_model(s)
        bid = batches.create_textbook_batch(s, {"document_id": did, "settings": {"model_id": mid}}).id
    _register(mid, flaky)
    out = _run(bid)
    assert out["status"] == "completed_with_failures" and out["failed"] == 1
    with session_scope() as s:
        b = s.get(GenerationBatch, bid)
        bad = next(c for c in b.chunks if c.status == "failed")
        assert "malformed JSON" in bad.error and bad.raw_output.startswith("Sure!") and bad.metrics["json_valid"] is False
        good = next(c for c in b.chunks if c.status == "done")
        kept = list(good.created_question_ids)
    n_before = calls["n"]
    out2 = _run(bid, retry_failed=True)
    assert out2["status"] == "completed"
    assert calls["n"] == n_before + 1  # only the failed chunk was re-run
    with session_scope() as s:
        assert s.query(Question).filter_by(generation_batch_id=bid).count() == 3
        assert all(s.get(Question, q) for q in kept)  # earlier results were not lost


def test_missing_fields_invalid_marks_and_duplicates(gen):
    from nexora_eval.dataset import batches
    from nexora_eval.db import session_scope
    from nexora_eval.orm import GenerationBatch, Question

    item = {"question_text": "Explain how water moves from the soil into a root hair cell.", "question_type": "explanation",
            "difficulty": "medium", "marks": 2, "reference_answer": "By osmosis from the soil into the root hair.",
            "rubric": [{"description": "osmosis", "marks": 1}, {"description": "soil to root hair", "marks": 1}]}

    def responder(msgs):
        return json.dumps({"questions": [
            {"question_text": "Too short"},                                          # missing fields
            {**item, "question_text": "Name the process by which leaves lose water vapour.", "marks": 0},  # invalid marks
            {**item, "rubric": [{"description": "osmosis", "marks": 1}]},             # rubric 1 != marks 2 -> validation error
            item,                                                                     # duplicate of the previous one
        ]})

    with session_scope() as s:
        did = _doc(s, pages=(ORIGINAL_PASSAGE_P1,))
        mid = _mock_model(s)
        bid = batches.create_textbook_batch(s, {"document_id": did, "settings": {"model_id": mid, "questions_per_passage": 4}}).id
    _register(mid, responder)
    _run(bid)
    with session_scope() as s:
        c = s.get(GenerationBatch, bid).chunks[0]
        codes = {i["code"] for i in c.structural_issues}
        assert {"missing_field", "invalid_marks", "duplicate"} <= codes
        assert c.metrics["structural_rejects"] == 2 and c.metrics["duplicates"] == 1
        qs = s.query(Question).filter_by(generation_batch_id=bid).all()
        assert len(qs) == 1
        assert any(i["code"] == "incorrect_marks" and i["severity"] == "error" for i in qs[0].validation["issues"])
    # a second batch on the same passage cannot create the same question again
    with session_scope() as s:
        bid2 = batches.create_textbook_batch(s, {"document_id": did, "settings": {"model_id": mid, "questions_per_passage": 4}}).id
    _run(bid2)
    with session_scope() as s:
        assert s.query(Question).filter_by(generation_batch_id=bid2).count() == 0


def test_copied_text_is_rejected(gen):
    from nexora_eval.dataset import batches
    from nexora_eval.db import session_scope
    from nexora_eval.orm import GenerationBatch

    copied = "Transpiration is faster on hot, dry and windy days because water vapour moves away from the leaf more quickly?"

    with session_scope() as s:
        did = _doc(s, pages=(ORIGINAL_PASSAGE_P1,))
        mid = _mock_model(s)
        bid = batches.create_textbook_batch(s, {"document_id": did, "settings": {"model_id": mid, "questions_per_passage": 1}}).id
    _register(mid, lambda m: json.dumps({"questions": [{"question_text": copied, "question_type": "short_answer", "marks": 1,
                                                        "difficulty": "easy", "reference_answer": "yes",
                                                        "rubric": [{"description": "x", "marks": 1}]}]}))
    _run(bid)
    with session_scope() as s:
        c = s.get(GenerationBatch, bid).chunks[0]
        assert c.status == "failed" and any(i["code"] == "copied_text" for i in c.structural_issues), (c.error, c.structural_issues)


# ------------------------------------------------------------------ batch control
def test_batch_size_pause_resume_and_interrupted_recovery(gen):
    from nexora_eval.dataset import batches
    from nexora_eval.db import session_scope
    from nexora_eval.orm import GenerationBatch, Question

    with session_scope() as s:
        did = _doc(s)
        mid = _mock_model(s)
        bid = batches.create_textbook_batch(s, {"document_id": did, "settings": {"model_id": mid, "batch_size": 1}}).id
    _register(mid, good_textbook_responder)
    out = _run(bid)
    assert out["status"] == "paused" and out["done"] == 1 and out["pending"] == 1
    # simulate a crash in the middle of the second chunk
    with session_scope() as s:
        b = s.get(GenerationBatch, bid)
        nxt = next(c for c in b.chunks if c.status == "pending")
        nxt.status = "running"
        b.status = "running"
    out = _run(bid)
    assert out["status"] == "completed" and out["done"] == 2
    with session_scope() as s:
        assert s.query(Question).filter_by(generation_batch_id=bid).count() == 3


def test_cancellation_stops_generation(gen):
    from nexora_eval.dataset import batches
    from nexora_eval.db import session_scope
    from nexora_eval.jobs import JobCancelled, JobContext
    from nexora_eval.orm import GenerationBatch, Job

    with session_scope() as s:
        did = _doc(s)
        mid = _mock_model(s)
        bid = batches.create_textbook_batch(s, {"document_id": did, "settings": {"model_id": mid}}).id
        s.add(Job(id="job_cancel_me", kind="dataset.batch_run", status="running", params={"batch_id": bid}))

    def cancel_during(msgs):
        with session_scope() as s:
            s.get(Job, "job_cancel_me").cancel_requested = True
        return good_textbook_responder(msgs)

    _register(mid, cancel_during)
    with pytest.raises(JobCancelled):
        batches._job_batch_run(JobContext(job_id="job_cancel_me", params={"batch_id": bid}))
    with session_scope() as s:
        b = s.get(GenerationBatch, bid)
        assert b.status == "paused"
        assert sum(1 for c in b.chunks if c.status == "pending") >= 1  # unfinished work stays pending for resume


def test_cancelled_provider_request():
    from nexora_eval.config import GenerationDefaults
    from nexora_eval.providers.base import ProviderCancelled
    from nexora_eval.providers.mock import MockProvider

    ev = threading.Event()
    ev.set()
    with pytest.raises(ProviderCancelled):
        MockProvider("m", lambda m: "x").chat([{"role": "user", "content": "hi"}], GenerationDefaults(), cancel=ev)


# ------------------------------------------------------------------ exam answers
EXAM_PAGES = ("ZIMSEC Biology Paper 2\nNovember 2023\nSECTION A\n1. (a) Define the term osmosis. [2]\n"
              "(b) State two functions of the xylem. [2]\n2. Name the parts labelled A and B in Figure 2.1. [2]\n"
              "3. Which gas is released during photosynthesis?\nA Carbon dioxide\nB Oxygen\nC Nitrogen\nD Hydrogen\n",)


def exam_responder(msgs):
    u = msgs[-1]["content"]
    if "osmosis" in u:
        return json.dumps({"topic": "Transport", "understanding": "define osmosis", "working": None,
                           "final_answer": "Movement of water through a partially permeable membrane",
                           "reference_answer": "Osmosis is the movement of water molecules from a dilute solution to a concentrated "
                           "solution through a partially permeable membrane.",
                           "rubric_mode": "all", "rubric": [{"description": "water movement dilute to concentrated", "marks": 1},
                                                            {"description": "partially permeable membrane", "marks": 1}],
                           "confidence": 0.9, "uncertain": False})
    if "xylem" in u:
        return json.dumps({"reference_answer": "Transports water and mineral salts; supports the plant.",
                           "rubric_mode": "pool", "rubric": [{"description": "water transport", "marks": 1},
                                                             {"description": "mineral transport", "marks": 1},
                                                             {"description": "support", "marks": 1}],
                           "confidence": 0.3, "missing_information": [], "uncertain": False})
    if "Which gas" in u:
        return json.dumps({"reference_answer": "Oxygen", "correct_option": "B", "rubric": [{"description": "B", "marks": 5}],
                           "confidence": 0.95})
    raise AssertionError("figure question must never be sent to the model")


def test_exam_answers_marks_visuals_uncertainty(gen):
    from nexora_eval.dataset import batches
    from nexora_eval.dataset.service import import_exam_questions
    from nexora_eval.dataset.validation import latest_answer, latest_rubric
    from nexora_eval.db import session_scope
    from nexora_eval.orm import GenerationBatch, Question

    with session_scope() as s:
        did = _doc(s, status="PERMISSION_GRANTED", extraction=True, doc_type="exam_paper", pages=EXAM_PAGES, name="paper.txt")
        res = import_exam_questions(s, did)
        assert res["created"] == 4
        mid = _mock_model(s)
        qs = s.query(Question).filter_by(source_document_id=did).all()
        for q in qs:
            assert q.record_label == "SOURCE_EXAM_QUESTION" and q.exam_board == "ZIMSEC" and q.paper_number == "2"
            assert q.source_pages == [1] and q.question_text  # original wording kept
        osm = next(q for q in qs if "osmosis" in q.question_text)
        assert osm.subquestion_number == "(a)" and osm.exam_session == "November" and osm.marks == 2 and osm.marks_source == "printed"
        b = batches.create_answer_batch(s, {"document_id": did, "settings": {"model_id": mid}})
        bid = b.id
        blocked = [c for c in b.chunks if c.status == "blocked"]
        assert len(blocked) == 1 and "NEEDS_SOURCE_VISUAL_REVIEW" in blocked[0].error
    _register(mid, exam_responder)
    out = _run(bid)
    assert out["drafted"] == 3 and out["blocked"] == 1
    with session_scope() as s:
        qs = {q.question_text[:12]: q for q in s.query(Question).filter_by(source_document_id=did)}
        osm = next(q for k, q in qs.items() if "osmosis" in q.question_text)
        a = latest_answer(s, osm.id)
        assert a.is_official is False and a.source == "generated" and "partially permeable" in a.answer_text
        assert latest_rubric(s, osm.id).total_marks == 2 and "ANSWER_UNCERTAIN" not in osm.flags
        assert osm.generation_config["answer_generation"]["prompt_version"] == "exam-ans-v3"
        xy = next(q for q in qs.values() if "xylem" in q.question_text)
        assert "ANSWER_UNCERTAIN" in xy.flags  # low confidence
        fig = next(q for q in qs.values() if "Figure" in q.question_text)
        assert "NEEDS_SOURCE_VISUAL_REVIEW" in fig.flags and latest_answer(s, fig.id) is None
        assert any(i["code"] == "visual_review_required" for i in fig.validation["issues"])
        gas = next(q for q in qs.values() if "Which gas" in q.question_text)
        # marks were not printed: none invented; the rubric stays unallocated
        assert gas.marks is None and "MARKS_NOT_PRINTED" in gas.flags and latest_rubric(s, gas.id).total_marks == 0
        assert all(c["marks"] == 0 for c in latest_rubric(s, gas.id).criteria)
        assert s.get(GenerationBatch, bid).status == "completed"


def test_exam_permission_blocks_answer_generation(gen):
    from nexora_eval.dataset import batches
    from nexora_eval.dataset.service import import_exam_questions
    from nexora_eval.db import session_scope
    from nexora_eval.orm import DocumentProvenance, Question

    with session_scope() as s:
        did = _doc(s, status="UNKNOWN", doc_type="exam_paper", pages=EXAM_PAGES, name="p2.txt")
        with pytest.raises(PermissionError):
            import_exam_questions(s, did)
        # questions that exist from before (e.g. imported under the old policy) cannot get answers either
        s.add(Question(origin="exam_extracted", record_label="SOURCE_EXAM_QUESTION", source_document_id=did, source_pages=[1],
                       question_text="Define the term diffusion in living organisms.", marks=2, marks_source="printed",
                       subject="Biology", status="PENDING_REVIEW"))
        s.flush()
        mid = _mock_model(s)
        b = batches.create_answer_batch(s, {"document_id": did, "settings": {"model_id": mid}})
        assert all(c.status == "blocked" and "Permission" in c.error for c in b.chunks)
        assert s.query(DocumentProvenance).filter_by(document_id=did).one().permission_status == "UNKNOWN"


# ------------------------------------------------------------------ verification, review, benchmarks
def test_verification_independence_and_review_and_benchmark(gen):
    from nexora_eval.benchmarks import service as bsvc
    from nexora_eval.dataset import batches
    from nexora_eval.dataset.service import ReviewError, review_question
    from nexora_eval.db import session_scope
    from nexora_eval.orm import Question, QuestionVerification

    with session_scope() as s:
        did = _doc(s)
        gen_id = _mock_model(s, "Gen")
        ver_id = _mock_model(s, "Verifier")
        bid = batches.create_textbook_batch(s, {"document_id": did, "settings": {"model_id": gen_id}}).id
    _register(gen_id, good_textbook_responder)
    _register(ver_id, lambda m: json.dumps({"your_answer": "Xylem", "verdict": "agree", "issues": [], "rubric_ok": True}))
    _run(bid)
    with session_scope() as s:
        qids = [q.id for q in s.query(Question).filter_by(generation_batch_id=bid)]
        v_same = batches.create_verification_batch(s, {"question_ids": qids[:1], "settings": {"model_id": gen_id}}).id
        v_other = batches.create_verification_batch(s, {"question_ids": qids, "settings": {"model_id": ver_id}}).id
    _register(gen_id, lambda m: json.dumps({"verdict": "agree", "issues": []}))
    _run(v_same)
    _run(v_other)
    with session_scope() as s:
        vs = s.query(QuestionVerification).all()
        same = [v for v in vs if v.verifier_model_id == gen_id]
        other = [v for v in vs if v.verifier_model_id == ver_id]
        assert same and not same[0].independent  # same model verifying itself: clearly non-independent
        assert other and all(v.independent for v in other) and other[0].verifier_prompt_version == "verify-v1"
        q = s.get(Question, qids[0])
        assert q.verification_status == "verified_agree"  # the later, independent check
        assert q.status == "PENDING_REVIEW"  # verification never approves anything
        # human review: approve the clean ones
        approved = []
        for qid in qids:
            try:
                review_question(s, qid, "approve")
                approved.append(qid)
            except ReviewError:
                pass
        assert approved
        assert s.get(Question, approved[0]).status == "APPROVED"
        review_question(s, qids[-1], "needs_revision", "check wording")
        approved = [q for q in approved if q != qids[-1]]
        # benchmark categories: a synthetic suite takes only synthetic questions
        suite = bsvc.create_suite(s, "Synthetic Biology", None, "formal", "synthetic_textbook")
        exam_suite = bsvc.create_suite(s, "Exam Biology", None, "formal", "exam_paper")
        v = suite.versions[0]
        add = bsvc.add_questions(s, v.id, approved)
        assert add["added"] == len(approved), add
        add2 = bsvc.add_questions(s, exam_suite.versions[0].id, approved)
        assert add2["added"] == 0 and "does not belong" in add2["rejected"][0]["reason"]


def test_near_duplicates_never_cross_splits(gen):
    from nexora_eval.benchmarks import service as bsvc
    from nexora_eval.db import session_scope
    from nexora_eval.orm import Question

    with session_scope() as s:
        ids = []
        for i in range(12):
            text = (f"Explain why transpiration is faster on a hot windy day number {i}" if i < 4 else
                    f"Unrelated question {i}: describe the structure of organ {i} and its role in system {i * 7}")
            q = Question(origin="manual", record_label="MANUAL_QUESTION", question_text=text, marks=1, subject="Biology",
                         status="APPROVED")
            s.add(q)
            s.flush()
            ids.append(q.id)
        suite = bsvc.create_suite(s, "Mixed", None, "exploratory", "mixed")
        v = suite.versions[0]
        bsvc.add_questions(s, v.id, ids)
        groups = bsvc.near_duplicate_groups([s.get(Question, i) for i in ids])
        assert any(len(g) == 4 for g in groups)
        for seed in range(10):
            bsvc.assign_splits(s, v.id, seed, {"dev": 0.3, "validation": 0.3, "test": 0.4})
            assert bsvc.split_leakage(s, v) == []
        a = bsvc.assign_splits(s, v.id, 3, {"dev": 0.3, "validation": 0.3, "test": 0.4})
        b = bsvc.assign_splits(s, v.id, 3, {"dev": 0.3, "validation": 0.3, "test": 0.4})
        assert a == b  # reproducible with the same seed


# ------------------------------------------------------------------ resources & runtime
def test_resource_gate_blocks_low_ram_and_foreign_runtime():
    from nexora_eval.modellab.resources import assess_download, assess_model_start

    meta = {"n_layer": 24, "n_embd": 896, "n_head": 14, "n_head_kv": 2}
    hw_low = {"ram_total_mb": 7400, "ram_available_mb": 700}
    a = assess_model_start(491_400_032, meta, 4096, hw=hw_low, processes=[])
    assert not a["allowed"] and "Not enough free RAM" in a["reasons"][0]
    hw_ok = {"ram_total_mb": 7400, "ram_available_mb": 3000}
    assert assess_model_start(491_400_032, meta, 4096, hw=hw_ok, processes=[])["allowed"]
    # our own resident model is unloaded first, so its RAM counts as reclaimable
    assert assess_model_start(491_400_032, meta, 4096, hw=hw_low, processes=[], owned_rss_mb=900)["allowed"]
    foreign = [{"pid": 1, "name": "llama-server.exe", "rss_mb": 30, "owned_by_this_app": False, "model": "x.gguf"}]
    b = assess_model_start(491_400_032, meta, 4096, hw=hw_ok, processes=foreign)
    assert not b["allowed"] and "Another model runtime" in b["reasons"][0]
    assert assess_model_start(491_400_032, meta, 4096, hw=hw_ok, processes=foreign, allow_foreign_runtime=True)["allowed"]
    # a model needing more than 60% of RAM is never started
    assert not assess_model_start(6_000_000_000, meta, 4096, hw={"ram_total_mb": 7400, "ram_available_mb": 7000}, processes=[])["allowed"]
    import tempfile
    assert not assess_download(10**15, tempfile.gettempdir())["allowed"]


def test_model_loading_refused_by_resource_gate(gen, tmp_path, monkeypatch):
    from nexora_eval.config import GenerationDefaults, update_settings
    from nexora_eval.db import session_scope
    from nexora_eval.modellab import resources, service as ms
    from nexora_eval.modellab.gguf import write_test_gguf
    from nexora_eval.modellab.resources import ResourceBlocked

    fake_bin = tmp_path / "llama-server.exe"
    fake_bin.write_bytes(b"not run")
    update_settings({"llama_server_path": str(fake_bin)})
    f = tmp_path / "m.gguf"
    write_test_gguf(f)
    monkeypatch.setattr(ms, "assess_model_start", lambda *a, **k: resources.assess_model_start(
        *a, **{**k, "hw": {"ram_total_mb": 4000, "ram_available_mb": 100}, "processes": []}))
    started = []
    monkeypatch.setattr(ms.loaded_models, "load", lambda *a, **k: started.append(a))
    with session_scope() as s:
        m = ms.register_gguf(s, f, source_type="local_import")
        with pytest.raises(ResourceBlocked):
            ms.provider_for_model(s, m, GenerationDefaults())
        out = ms.test_prompt(s, m.id, "hi", GenerationDefaults())
        assert out["blocked"] and m.verification_status != "failed"  # not a model failure
    assert not started  # llama-server was never launched


class _FakeLlamaServer(http.server.BaseHTTPRequestHandler):
    bodies: list = []

    def log_message(self, *a):  # quiet
        pass

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _FakeLlamaServer.bodies.append(body)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        n = 3 if body.get("max_tokens", 0) < 100 else 200
        try:
            for i in range(n):
                ev = {"choices": [{"delta": {"content": "{\"a\": 1}" if i == 0 else " "}}]}
                self.wfile.write(f"data: {json.dumps(ev)}\n\n".encode())
                self.wfile.flush()
                time.sleep(0.01)
            ev = {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 7, "completion_tokens": n},
                  "timings": {"predicted_per_second": 50.0}}
            self.wfile.write(f"data: {json.dumps(ev)}\n\ndata: [DONE]\n\n".encode())
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass


def test_local_runtime_connection_generation_json_mode_and_cancel():
    from nexora_eval.config import GenerationDefaults
    from nexora_eval.providers.base import ProviderCancelled
    from nexora_eval.providers.openai_compat import OpenAICompatProvider

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeLlamaServer)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        p = OpenAICompatProvider("local", f"http://127.0.0.1:{srv.server_address[1]}/v1", "m", is_external=False,
                                 send_llamacpp_extras=True, max_retries=0)
        res = p.chat([{"role": "user", "content": "x"}], GenerationDefaults(max_tokens=10), json_mode=True)
        assert res.text.startswith('{"a": 1}') and res.prompt_tokens == 7 and res.completion_tokens == 3
        assert res.tokens_per_s == 50.0 and res.latency_ms > 0
        assert _FakeLlamaServer.bodies[-1]["response_format"] == {"type": "json_object"}
        ev = threading.Event()
        threading.Timer(0.3, ev.set).start()
        t0 = time.perf_counter()
        with pytest.raises(ProviderCancelled):
            p.chat([{"role": "user", "content": "x"}], GenerationDefaults(max_tokens=500), cancel=ev)
        assert time.perf_counter() - t0 < 1.9  # stopped well before the 2 s full stream
    finally:
        srv.shutdown()


# ------------------------------------------------------------------ download repair
def test_repair_download_rewrites_only_corrupt_blocks(tmp_path):
    from nexora_eval.modellab import service as ms

    blk = ms.REPAIR_BLOCK
    good = bytes((i * 7) % 251 for i in range(blk * 6 + 1234))
    sha = hashlib.sha256(good).hexdigest()
    target = tmp_path / "model.gguf"
    bad = bytearray(good)
    bad[blk * 2 + 10: blk * 2 + 20] = b"X" * 10  # corrupt block 2
    ms.quarantined_path(target).write_bytes(bytes(bad))
    served = {"bytes": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        start = int(req.headers["Range"].split("=")[1].rstrip("-"))
        served["bytes"] += len(good) - start
        return httpx.Response(206, content=good[start:])

    res = ms.repair_download(None, "https://example.org/model.gguf", target, sha, len(good), start_offset=blk,
                             stop_after_clean_blocks=1, client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    assert res["verified"] and res["rewritten_blocks"] == 1 and res["early_stop"]
    assert target.read_bytes() == good and not ms.quarantined_path(target).exists()


def test_generation_model_comparison(gen):
    from nexora_eval.dataset import batches
    from nexora_eval.db import session_scope

    with session_scope() as s:
        did = _doc(s)
        mid = _mock_model(s)
        bid = batches.create_textbook_batch(s, {"document_id": did, "settings": {"model_id": mid}}).id
    _register(mid, good_textbook_responder)
    _run(bid)
    with session_scope() as s:
        rows = batches.generation_model_comparison(s)
    r = rows[0]
    assert r["task"] == "textbook" and r["is_dry_run"] and r["json_validity_rate"] == 1.0
    assert r["task_completion_rate"] == 1.0 and r["questions"] == 3 and r["structural_validity_rate"] == 1.0


def test_placeholder_echo_rejected():
    """Real Qwen2.5-0.5B output (2026-12-11) copied template values; these must never be stored as content."""
    from nexora_eval.dataset.validation import is_placeholder, placeholder_issues

    assert is_placeholder("...") and is_placeholder("creditable point") and is_placeholder("the full model answer")
    assert not is_placeholder("Water moves up the xylem by transpiration pull.")
    bad = {"question_text": "What is the role of water in living cells?", "reference_answer": "the full model answer\nFinal answer: ...",
           "rubric": [{"description": "creditable point", "marks": 1}]}
    codes = [i["code"] for i in placeholder_issues(bad)]
    assert codes.count("placeholder_text") == 2
    good = {"question_text": "Explain why leaves lose water.", "reference_answer": "Water evaporates from leaf cells and leaves via stomata.",
            "rubric": [{"description": "evaporation from leaf cells", "marks": 1}, {"description": "exits through stomata", "marks": 1}]}
    assert placeholder_issues(good) == []
