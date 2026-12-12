"""Benchmark suites, versions, splits, publishing (freezing) and hidden-test protection."""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..dataset.validation import jaccard, latest_answer, latest_rubric, normalise, shingles, validate_question
from ..db import utcnow
from ..documents.service import check_benchmark_use
from ..orm import BenchmarkQuestion, BenchmarkSuite, BenchmarkVersion, Document, Question, audit

SPLITS = ("dev", "validation", "test")
#: benchmark category -> question origins it accepts (source category is preserved per question)
CATEGORIES = {
    "synthetic_textbook": {"textbook_generated"},
    "exam_paper": {"exam_extracted"},
    "mixed": {"textbook_generated", "exam_extracted", "manual"},
}
NEAR_DUP_THRESHOLD = 0.7


class BenchmarkError(Exception):
    pass


def create_suite(session: Session, name: str, description: str | None, purpose: str = "formal",
                 category: str = "mixed", workspace_id: str | None = None) -> BenchmarkSuite:
    if category not in CATEGORIES:
        raise BenchmarkError(f"Unknown category {category}; use one of {sorted(CATEGORIES)}")
    if session.scalar(select(BenchmarkSuite).where(func.lower(BenchmarkSuite.name) == name.lower())):
        raise BenchmarkError("A benchmark with this name already exists")
    s = BenchmarkSuite(name=name.strip(), description=description, category=category, workspace_id=workspace_id)
    s.versions.append(BenchmarkVersion(version=1, status="draft", purpose=purpose))
    session.add(s)
    session.flush()
    audit(session, "benchmark.create", "benchmark_suite", s.id, name=name)
    return s


def _draft(session: Session, version_id: str) -> BenchmarkVersion:
    v = session.get(BenchmarkVersion, version_id)
    if not v:
        raise BenchmarkError("Benchmark version not found")
    if v.status != "draft":
        raise BenchmarkError("This version is published and frozen. Create a new version to make changes.")
    return v


def add_questions(session: Session, version_id: str, question_ids: list[str]) -> dict[str, Any]:
    v = _draft(session, version_id)
    suite = session.get(BenchmarkSuite, v.suite_id)
    allowed_origins = CATEGORIES.get(suite.category if suite else "mixed", CATEGORIES["mixed"])
    existing = {i.question_id for i in v.items}
    added, rejected = 0, []
    for qid in question_ids:
        if qid in existing:
            continue
        q = session.get(Question, qid)
        if not q:
            rejected.append({"id": qid, "reason": "not found"})
            continue
        if q.status in ("REJECTED", "RETIRED"):
            rejected.append({"id": qid, "reason": f"status {q.status}"})
            continue
        if v.purpose == "formal" and q.status != "APPROVED":
            rejected.append({"id": qid, "reason": "formal benchmarks accept APPROVED questions only"})
            continue
        if q.origin not in allowed_origins:
            rejected.append({"id": qid, "reason": f"{q.record_label or q.origin} does not belong in a '{suite.category}' benchmark"})
            continue
        perm = source_permission(session, q)
        if not perm["allowed"]:
            rejected.append({"id": qid, "reason": f"source permission: {perm['reason']}"})
            continue
        v.items.append(BenchmarkQuestion(question_id=qid))
        added += 1
    session.flush()
    return {"added": added, "rejected": rejected}


def source_permission(session: Session, q: Question) -> dict[str, Any]:
    if not q.source_document_id or q.origin == "manual":
        return {"allowed": True, "reason": "no source document"}
    doc = session.get(Document, q.source_document_id)
    return check_benchmark_use(doc.provenance if doc else None, "extraction" if q.origin == "exam_extracted" else "adaptation")


def near_duplicate_groups(questions: list[Question], threshold: float = NEAR_DUP_THRESHOLD) -> list[list[str]]:
    """Union-find clusters of identical or near-identical questions (3-word shingle Jaccard)."""
    parent = {q.id: q.id for q in questions}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    sh = {q.id: shingles(q.question_text or "", 3) for q in questions}
    norm = {q.id: normalise(q.question_text or "") for q in questions}
    ids = sorted(parent)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if norm[a] == norm[b] or jaccard(sh[a], sh[b]) >= threshold:
                parent[find(a)] = find(b)
    groups: dict[str, list[str]] = defaultdict(list)
    for x in ids:
        groups[find(x)].append(x)
    return sorted((sorted(g) for g in groups.values()), key=lambda g: g[0])


def remove_questions(session: Session, version_id: str, question_ids: list[str]) -> int:
    v = _draft(session, version_id)
    n = 0
    for item in list(v.items):
        if item.question_id in question_ids:
            session.delete(item)
            n += 1
    return n


def assign_splits(session: Session, version_id: str, seed: int, ratios: dict[str, float]) -> dict[str, int]:
    """Deterministic, subject-stratified split. Same membership + seed -> same split."""
    v = _draft(session, version_id)
    total = sum(ratios.get(k, 0) for k in SPLITS)
    if total <= 0:
        raise BenchmarkError("Split ratios must be positive")
    norm = {k: ratios.get(k, 0) / total for k in SPLITS}
    qmap = {q.id: q for q in session.scalars(select(Question).where(Question.id.in_([i.question_id for i in v.items])))}
    items_by_q = {i.question_id: i for i in v.items}
    # Near-duplicate questions are kept together so no near-copy leaks across dev/validation/test.
    groups = near_duplicate_groups(list(qmap.values()))
    by_subject: dict[str, list[list[str]]] = defaultdict(list)
    for g in groups:
        by_subject[qmap[g[0]].subject or "?"].append(g)
    rng = random.Random(seed)
    counts: Counter[str] = Counter()
    for subj in sorted(by_subject):
        grp = by_subject[subj]
        rng.shuffle(grp)
        n = sum(len(g) for g in grp)
        n_dev = round(n * norm["dev"])
        n_val = round(n * norm["validation"])
        placed = 0
        for g in grp:
            split = "dev" if placed < n_dev else "validation" if placed < n_dev + n_val else "test"
            for qid in g:
                items_by_q[qid].split = split
                counts[split] += 1
            placed += len(g)
    v.split_seed, v.split_ratios = seed, norm
    dup_groups = sum(1 for g in groups if len(g) > 1)
    audit(session, "benchmark.split", "benchmark_version", version_id, seed=seed, ratios=norm, counts=dict(counts),
          near_duplicate_groups=dup_groups)
    return dict(counts)


def split_leakage(session: Session, v: BenchmarkVersion) -> list[str]:
    qmap = {q.id: q for q in session.scalars(select(Question).where(Question.id.in_([i.question_id for i in v.items])))}
    split_of = {i.question_id: i.split for i in v.items}
    problems = []
    for g in near_duplicate_groups(list(qmap.values())):
        splits = {split_of[x] for x in g}
        if len(splits) > 1:
            problems.append(f"near-duplicates {', '.join(g)} are split across {', '.join(sorted(str(s) for s in splits))}")
    return problems


def snapshot_question(session: Session, q: Question) -> dict[str, Any]:
    ans, rub = latest_answer(session, q.id), latest_rubric(session, q.id)
    return {
        "question_id": q.id, "revision": q.revision, "origin": q.origin, "question_number": q.question_number,
        "stem_context": q.stem_context, "question_text": q.question_text, "question_type": q.question_type,
        "options": q.options, "marks": q.marks, "subject": q.subject, "topic": q.topic, "level": q.level,
        "difficulty": q.difficulty, "language": q.language, "exam_year": q.exam_year, "has_diagram": q.has_diagram,
        "auto_scorable": q.auto_scorable, "source_document_id": q.source_document_id, "source_pages": q.source_pages,
        "status_at_publish": q.status, "flags": q.flags, "record_label": q.record_label,
        "provenance": {"generation_model_id": q.generation_model_id, "prompt_version": q.prompt_version,
                       "generation_batch_id": q.generation_batch_id, "verification_status": q.verification_status,
                       "exam_board": q.exam_board, "exam_session": q.exam_session, "paper_number": q.paper_number,
                       "subquestion_number": q.subquestion_number, "subtopic": q.subtopic, "form": q.form},
        "answer": None if not ans else {
            "id": ans.id, "version": ans.version, "text": ans.answer_text, "working": ans.working,
            "alternatives": ans.alternatives, "correct_option": ans.correct_option, "numeric_answer": ans.numeric_answer,
            "numeric_tolerance": ans.numeric_tolerance, "numeric_rel_tolerance": ans.numeric_rel_tolerance, "unit": ans.unit,
            "source": ans.source, "is_official": ans.is_official, "reviewed": ans.reviewed,
        },
        "rubric": None if not rub else {
            "id": rub.id, "version": rub.version, "criteria": rub.criteria, "total_marks": rub.total_marks, "mode": rub.mode,
            "reviewed": rub.reviewed,
        },
    }


def publish(session: Session, version_id: str) -> dict[str, Any]:
    v = _draft(session, version_id)
    if not v.items:
        raise BenchmarkError("Cannot publish an empty benchmark")
    if any(i.split is None for i in v.items):
        raise BenchmarkError("Assign dataset splits before publishing")
    problems = []
    corpus = list(session.scalars(select(Question)))
    for item in v.items:
        q = session.get(Question, item.question_id)
        assert q is not None
        if v.purpose == "formal":
            if q.status != "APPROVED":
                problems.append(f"{q.id}: not approved")
                continue
            val = validate_question(session, q, corpus)
            if val["errors"]:
                problems.append(f"{q.id}: {val['errors']} validation error(s)")
            ans, rub = latest_answer(session, q.id), latest_rubric(session, q.id)
            if ans and not ans.reviewed or rub and not rub.reviewed:
                problems.append(f"{q.id}: answer key or rubric changed since approval")
        perm = source_permission(session, q)
        if not perm["allowed"]:
            problems.append(f"{q.id}: source permission - {perm['reason']}")
    problems += split_leakage(session, v)
    if problems:
        raise BenchmarkError("Cannot publish: " + "; ".join(problems[:20]))
    for item in v.items:
        item.snapshot = snapshot_question(session, session.get(Question, item.question_id))  # type: ignore[arg-type]
    snaps = [i.snapshot for i in v.items]
    v.summary = {
        "questions": len(snaps),
        "total_marks": sum((s.get("marks") or 0) for s in snaps),
        "subjects": dict(Counter(s.get("subject") or "?" for s in snaps)),
        "levels": dict(Counter(s.get("level") or "?" for s in snaps)),
        "topics": dict(Counter(s.get("topic") or "?" for s in snaps).most_common(30)),
        "question_types": dict(Counter(s.get("question_type") for s in snaps)),
        "difficulty": dict(Counter(s.get("difficulty") or "unrated" for s in snaps)),
        "splits": dict(Counter(i.split for i in v.items)),
        "origins": dict(Counter(s.get("origin") for s in snaps)),
        "record_labels": dict(Counter(s.get("record_label") or "?" for s in snaps)),
        "official_answer_keys": sum(1 for s in snaps if (s.get("answer") or {}).get("is_official")),
        "not_auto_scorable": sum(1 for s in snaps if not s.get("auto_scorable")),
    }
    v.status = "published"
    v.published_at = utcnow()
    audit(session, "benchmark.publish", "benchmark_version", version_id, summary=v.summary)
    return v.summary


def new_version(session: Session, suite_id: str, copy_from: str | None = None, purpose: str | None = None) -> BenchmarkVersion:
    suite = session.get(BenchmarkSuite, suite_id)
    if not suite:
        raise BenchmarkError("Suite not found")
    if any(v.status == "draft" for v in suite.versions):
        raise BenchmarkError("This suite already has a draft version")
    src = session.get(BenchmarkVersion, copy_from) if copy_from else (suite.versions[-1] if suite.versions else None)
    nv = BenchmarkVersion(suite_id=suite_id, version=max((v.version for v in suite.versions), default=0) + 1, status="draft",
                          purpose=purpose or (src.purpose if src else "formal"), marking_rules=dict(src.marking_rules) if src else {},
                          split_seed=src.split_seed if src else 1234, split_ratios=dict(src.split_ratios) if src else {"dev": .2, "validation": .2, "test": .6})
    if src:
        for i in src.items:
            nv.items.append(BenchmarkQuestion(question_id=i.question_id, split=i.split))
    session.add(nv)
    session.flush()
    audit(session, "benchmark.new_version", "benchmark_version", nv.id, from_version=src.id if src else None)
    return nv


def retire(session: Session, version_id: str) -> None:
    v = session.get(BenchmarkVersion, version_id)
    if not v or v.status != "published":
        raise BenchmarkError("Only published versions can be retired")
    v.status = "retired"
    audit(session, "benchmark.retire", "benchmark_version", version_id)


def version_items_view(session: Session, version_id: str, reveal_hidden: bool = False) -> list[dict[str, Any]]:
    """Items for display. Hidden-test (split=test) questions and keys are masked unless the
    caller explicitly reveals them (which is audited)."""
    v = session.get(BenchmarkVersion, version_id)
    if not v:
        raise BenchmarkError("not found")
    if reveal_hidden:
        audit(session, "benchmark.reveal_hidden_test", "benchmark_version", version_id)
    out = []
    for item in v.items:
        snap = item.snapshot
        q = session.get(Question, item.question_id)
        base = snap or (snapshot_question(session, q) if q else {})
        hidden = item.split == "test" and not reveal_hidden
        out.append({
            "item_id": item.id, "question_id": item.question_id, "split": item.split, "hidden": hidden,
            "question_number": base.get("question_number"),
            "subject": base.get("subject"), "question_type": base.get("question_type"), "marks": base.get("marks"),
            "difficulty": base.get("difficulty"), "topic": base.get("topic"),
            "question_text": "[hidden test question]" if hidden else base.get("question_text"),
            "answer": None if hidden else base.get("answer"), "rubric": None if hidden else base.get("rubric"),
            "status": q.status if q else None, "frozen": snap is not None,
        })
    return out
