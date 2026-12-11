r"""Create (or verify) the reproducible QWEN_0.5B_SMOKE_TEST_V1 benchmark.

Idempotent: if the suite is already published it prints its ids and changes nothing. If an
earlier run left a draft, missing questions are added and the draft is published.

Usage:
    backend\.venv\Scripts\python.exe scripts\create_smoke_dataset.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import func, select  # noqa: E402

from nexora_eval.benchmarks import service as benchmarks  # noqa: E402
from nexora_eval.dataset.service import review_question, save_manual_answer  # noqa: E402
from nexora_eval.dataset.validation import content_hash  # noqa: E402
from nexora_eval.db import migrate, session_scope  # noqa: E402
from nexora_eval.evaluation import smoke_specs  # noqa: E402
from nexora_eval.orm import BenchmarkSuite, Question  # noqa: E402

RUBRIC = [
    ("Factual correctness", 5),
    ("Completeness of required points", 5),
    ("Explanation, reasoning or working", 5),
    ("Instruction following", 5),
]


def _published(suite: BenchmarkSuite):
    return next((v for v in suite.versions if v.status == "published"), None)


def _ensure_question(session, spec: dict) -> Question:
    text = spec["question"]
    h = content_hash(text)
    q = session.scalar(select(Question).where(Question.content_hash == h).order_by(Question.created_at))
    if q is None:
        q = Question(
            origin="manual", question_number=spec["code"], question_text=text,
            question_type="calculation" if spec.get("numeric") else "explanation" if spec.get("facts") else "short_answer",
            marks=20, marks_source="manual", subject=spec["subject"], topic=spec["topic"],
            level="GCSE / IGCSE", difficulty=spec["difficulty"], status="DRAFT",
            record_label="MANUAL_QUESTION", auto_scorable=True, content_hash=h,
        )
        session.add(q)
        session.flush()
    if q.status != "APPROVED":
        num = spec.get("numeric") or {}
        save_manual_answer(session, q.id, {
            "reference_answer": spec["reference"],
            "working": spec["reference"].replace("\n", " "),
            "numeric_answer": num.get("value"),
            "unit": num.get("unit") or None,
            "acceptable_alternatives": [],
            "common_misconceptions": [],
            "rubric_mode": "all",
            "rubric": [{"description": d, "marks": m} for d, m in RUBRIC],
        })
        review_question(session, q.id, "approve", "Reviewed when the Phase 2 smoke dataset was created")
    return q


def main() -> int:
    migrate()
    with session_scope() as session:
        suite = session.scalar(select(BenchmarkSuite).where(
            func.lower(BenchmarkSuite.name) == smoke_specs.DATASET_NAME.lower()))
        if suite is None:
            suite = benchmarks.create_suite(
                session, smoke_specs.DATASET_NAME,
                "Preliminary Phase 2 smoke test: 10 fixed questions for one small local model. "
                "Not an official examination and not a measure of general academic competence.",
                purpose="formal", category="mixed")

        done = _published(suite)
        if done is not None:
            print(json.dumps({"suite_id": suite.id, "version_id": done.id, "status": done.status,
                              "questions": len(done.items), "note": "already published; nothing changed"}, indent=2))
            return 0

        version = next(v for v in suite.versions if v.status == "draft")
        by_code: dict[str, str] = {}
        # Reuse ids recorded by an earlier interrupted run where possible.
        for item in version.items:
            q = session.get(Question, item.question_id)
            if q and q.question_number:
                by_code[q.question_number] = q.id
        for spec in smoke_specs.QUESTIONS:
            if spec["code"] not in by_code:
                by_code[spec["code"]] = _ensure_question(session, spec).id
            else:
                _ensure_question(session, spec)
        added = benchmarks.add_questions(session, version.id, list(by_code.values()))
        if added["rejected"]:
            raise SystemExit(f"Questions rejected by the benchmark service: {added['rejected']}")
        for item in version.items:
            item.split = "validation"
        version.marking_rules = smoke_specs.build_marking_rules(by_code)
        summary = benchmarks.publish(session, version.id)
        print(json.dumps({"suite_id": suite.id, "version_id": version.id, "status": version.status,
                          "question_ids": by_code, "summary": summary}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
