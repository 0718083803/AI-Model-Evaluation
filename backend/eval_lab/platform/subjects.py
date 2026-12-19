"""Subject-scoped benchmark views built on the existing versioned dataset engine."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..orm import Dataset, DatasetRecord, DatasetVersion, Experiment, LLMModel
from . import workspaces

SUBJECTS = (
    ("mathematics", "Mathematics"),
    ("english", "English"),
    ("geography", "Geography"),
    ("history", "History"),
    ("chemistry", "Chemistry"),
)
APPROVED = "approved_for_benchmarking"


def subject_name(slug: str) -> str | None:
    return dict(SUBJECTS).get(slug)


def _versions(session: Session, ds: Dataset) -> list[DatasetVersion]:
    return list(session.scalars(select(DatasetVersion).where(DatasetVersion.dataset_id == ds.id)
                                .order_by(DatasetVersion.version.desc())))


def _records(session: Session, v: DatasetVersion) -> list[DatasetRecord]:
    return list(session.scalars(select(DatasetRecord).where(DatasetRecord.version_id == v.id)
                                .order_by(DatasetRecord.external_id, DatasetRecord.id)))


def dataset_hash(records: list[DatasetRecord]) -> str:
    payload = [{
        "id": r.external_id, "input": r.input, "reference": r.reference,
        "metadata": r.metadata_json, "split": r.split,
    } for r in records]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _status(metadata: dict[str, Any] | None) -> str:
    return str((metadata or {}).get("verification_status") or "")


def version_summary(session: Session, v: DatasetVersion) -> dict[str, Any]:
    recs = _records(session, v)
    statuses = Counter(_status(r.metadata_json) or "not_declared" for r in recs)
    approved = statuses.get(APPROVED, 0)
    rejected = statuses.get("rejected", 0)
    topics = Counter(str((r.metadata_json or {}).get("topic") or "unspecified") for r in recs)
    difficulty = Counter(str((r.metadata_json or {}).get("difficulty") or "unrated") for r in recs)
    splits = Counter(r.split or "unassigned" for r in recs)
    methods = Counter(str(((r.metadata_json or {}).get("evaluation") or {}).get("method") or "none") for r in recs)
    declared = any(_status(r.metadata_json) for r in recs)
    blockers = {k: n for k, n in statuses.items() if k != APPROVED} if declared else {}
    experiments = list(session.scalars(select(Experiment).where(Experiment.dataset_version_id == v.id)
                                       .order_by(Experiment.created_at.desc())))
    return {
        "version_id": v.id, "version": v.version, "status": v.status, "record_count": v.record_count,
        "total": len(recs), "approved": approved, "pending": len(recs) - approved - rejected,
        "rejected": rejected, "status_counts": dict(statuses), "subject_declared": declared,
        "topics": dict(topics), "difficulty": dict(difficulty), "splits": dict(splits),
        "methods": dict(methods), "dataset_sha256": dataset_hash(recs),
        "canonical_dataset_sha256": dataset_hash(recs),
        "source_artifact_sha256": (v.source or {}).get("sha256"),
        "source_sha256": (v.source or {}).get("sha256"),
        "freeze_ready": bool(recs) and not blockers,
        "freeze_blockers": blockers,
        "frozen_at": v.frozen_at.isoformat() if v.frozen_at else None,
        "split_seed": (v.split_config or {}).get("seed"),
        "experiments": [{
            "id": e.id, "name": e.name, "status": e.status, "split": e.split, "repeats": e.repeats,
            "created_at": e.created_at.isoformat(), "finished_at": e.finished_at.isoformat() if e.finished_at else None,
            "models": len(e.models),
        } for e in experiments],
    }


def _dataset_for(session: Session, ws_id: str, name: str) -> Dataset | None:
    return session.scalar(select(Dataset).where(Dataset.workspace_id == ws_id, Dataset.name == name,
                                                Dataset.archived_at.is_(None)).order_by(Dataset.created_at.desc()))


def subject_card(session: Session, ws_id: str, slug: str, name: str) -> dict[str, Any]:
    ds = _dataset_for(session, ws_id, f"Nexora {name} Benchmark")
    if ds is None:
        return {"subject": slug, "subject_name": name, "available": False, "versions": []}
    versions = _versions(session, ds)
    latest = versions[0] if versions else None
    return {
        "subject": slug, "subject_name": name, "available": latest is not None,
        "dataset_id": ds.id, "dataset_name": ds.name, "description": ds.description,
        "versions": [version_summary(session, v) for v in versions],
        "latest": version_summary(session, latest) if latest else None,
    }


def list_subject_cards(session: Session, workspace_id: str | None) -> dict[str, Any]:
    ws = workspaces.resolve(session, workspace_id)
    cards = [subject_card(session, ws.id, slug, name) for slug, name in SUBJECTS]
    models = list(session.scalars(select(LLMModel).order_by(LLMModel.created_at.desc())))
    available_models = [{
        "id": m.id, "name": m.name, "publisher": m.publisher, "quantization": m.quantization,
        "file_format": m.file_format, "runtime": m.runtime, "licence": m.licence,
        "verification_status": m.verification_status,
        "ready": m.verification_status in ("load_ok", "test_prompt_ok"),
        "files_present": sum(1 for f in m.files if f.status == "present"),
    } for m in models]
    return {"workspace_id": ws.id, "workspace_name": ws.name, "subjects": cards,
            "models": available_models, "isolation": "Each subject resolves to its own dataset version; "
                                                      "experiments always reference one version."}


def subject_detail(session: Session, workspace_id: str | None, slug: str) -> dict[str, Any] | None:
    name = subject_name(slug)
    if name is None:
        return None
    ws = workspaces.resolve(session, workspace_id)
    return subject_card(session, ws.id, slug, name)
