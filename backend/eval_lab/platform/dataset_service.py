"""Universal dataset lifecycle: import, validation, versioning, splits, freezing, duplicate detection."""
from __future__ import annotations

import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import utcnow
from ..orm import (
    EVALUATION_METHODS, Dataset, DatasetImport, DatasetRecord, DatasetVersion, Experiment, audit,
)
from . import importers, workspaces

SPLITS = ("train", "dev", "validation", "test")
VERIFICATION_STATUSES = ("draft", "automatically_checked", "independently_verified",
                         "approved_for_benchmarking", "rejected")
APPROVED = "approved_for_benchmarking"
DEFAULT_RATIOS = {"train": 0.7, "validation": 0.15, "test": 0.15}
MAX_ERRORS_STORED = 200


class DatasetError(ValueError):
    pass


DEFAULT_INSTRUCTIONS = {
    "qa": "Answer the question accurately and concisely.",
    "text_generation": "Write a high-quality response for the requested task.",
    "classification": "Answer with only the correct class label.",
    "structured_output": "Return only valid JSON that satisfies the requested structure.",
    "translation": "Translate the text faithfully into the target language.",
    "summarisation": "Summarise the text accurately and concisely.",
    "code_generation": "Write correct, readable code for the task.",
    "custom": "Complete the task described in the input.",
}


def default_evaluation(task_type: str) -> dict[str, Any]:
    method = {
        "qa": "normalized_match", "classification": "classification", "structured_output": "json_schema",
        "text_generation": "judge", "translation": "judge", "summarisation": "judge",
        "code_generation": "none", "custom": "none",
    }.get(task_type, "none")
    return {"method": method, "max_score": 1.0, "needs_human_review": method == "judge"}


def dataset_stats(session: Session, ds: Dataset) -> dict[str, Any]:
    versions = sorted(ds.versions, key=lambda v: v.version)
    latest = versions[-1] if versions else None
    out: dict[str, Any] = {
        "id": ds.id, "workspace_id": ds.workspace_id, "name": ds.name, "description": ds.description,
        "task_type": ds.task_type, "archived_at": ds.archived_at.isoformat() if ds.archived_at else None,
        "created_at": ds.created_at.isoformat(), "updated_at": ds.updated_at.isoformat(),
        "versions": [version_stats(v) for v in versions],
        "latest_version": ({**version_stats(latest), "computed_stats": compute_stats(session, latest)} if latest else None),
    }
    return out


def version_stats(v: DatasetVersion) -> dict[str, Any]:
    return {
        "id": v.id, "dataset_id": v.dataset_id, "version": v.version, "status": v.status,
        "record_count": v.record_count, "source": v.source, "split_config": v.split_config,
        "schema": v.schema_json, "stats": v.stats, "frozen_at": v.frozen_at.isoformat() if v.frozen_at else None,
        "created_at": v.created_at.isoformat(),
    }


def _get_dataset(session: Session, dataset_id: str, workspace_id: str | None = None) -> Dataset:
    ds = session.get(Dataset, dataset_id)
    if ds is None:
        raise DatasetError("Dataset not found")
    if workspace_id and ds.workspace_id != workspace_id:
        raise DatasetError("Dataset belongs to a different workspace")
    return ds


def create_dataset(session: Session, workspace_id: str, name: str, task_type: str, description: str | None = None) -> Dataset:
    ws = workspaces.resolve(session, workspace_id)
    name = (name or "").strip()
    if not name:
        raise DatasetError("Dataset name is required")
    if task_type not in importers.TASK_TYPES:
        raise DatasetError(f"Unknown task type; use one of {', '.join(importers.TASK_TYPES)}")
    if session.scalar(select(Dataset.id).where(Dataset.workspace_id == ws.id, func.lower(Dataset.name) == name.lower())):
        raise DatasetError("A dataset with this name already exists in this workspace")
    ds = Dataset(workspace_id=ws.id, name=name, description=description, task_type=task_type)
    session.add(ds)
    session.flush()
    audit(session, "dataset.create", "dataset", ds.id, workspace_id=ws.id, task_type=task_type)
    return ds


def update_dataset(session: Session, ds: Dataset, data: dict[str, Any]) -> Dataset:
    if data.get("name"):
        name = str(data["name"]).strip()
        clash = session.scalar(select(Dataset.id).where(Dataset.workspace_id == ds.workspace_id,
                                                       func.lower(Dataset.name) == name.lower(), Dataset.id != ds.id))
        if clash:
            raise DatasetError("A dataset with this name already exists in this workspace")
        ds.name = name
    if "description" in data:
        ds.description = data["description"]
    if data.get("task_type"):
        if data["task_type"] not in importers.TASK_TYPES:
            raise DatasetError("Unknown task type")
        if data["task_type"] != ds.task_type and ds.versions:
            raise DatasetError("The task type cannot change after versions exist; create a new dataset instead")
        ds.task_type = data["task_type"]
    audit(session, "dataset.update", "dataset", ds.id)
    return ds


def new_version(session: Session, ds: Dataset, schema: dict[str, Any] | None = None, source: dict[str, Any] | None = None) -> DatasetVersion:
    latest = session.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == ds.id).order_by(DatasetVersion.version.desc()))
    v = DatasetVersion(
        dataset_id=ds.id, version=(latest.version + 1) if latest else 1, status="draft",
        schema_json=schema or {"task_type": ds.task_type, "fields": {"input": {}, "reference": {}, "metadata": {}},
                               "evaluation": default_evaluation(ds.task_type),
                               "instruction": DEFAULT_INSTRUCTIONS.get(ds.task_type, "")},
        source=source or {"kind": "manual", "created_at": utcnow().isoformat()}, split_config={}, record_count=0,
    )
    session.add(v)
    session.flush()
    return v


def get_version(session: Session, version_id: str) -> DatasetVersion:
    v = session.get(DatasetVersion, version_id)
    if v is None:
        raise DatasetError("Dataset version not found")
    return v


def require_draft(v: DatasetVersion) -> None:
    if v.status not in ("draft", "ready"):
        raise DatasetError(f"Version is {v.status}; create a new draft version to make changes")


def _canonical_hash(rec: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(rec, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _row_record(row: dict[str, Any], mapping: dict[str, Any], schema: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []
    inp: dict[str, Any] = {}
    ref: dict[str, Any] = {}
    meta: dict[str, Any] = {}
    for target, spec in mapping["input"].items():
        value = row.get(spec["source"])
        if value in (None, ""):
            if spec.get("required"):
                errors.append(f"missing required input field '{target}'")
            continue
        inp[target] = value
    for target, spec in mapping["reference"].items():
        value = row.get(spec["source"])
        if value in (None, ""):
            if spec.get("required") or schema.get("required_reference"):
                errors.append(f"missing required reference field '{target}'")
            continue
        ref[target] = value
    for target, spec in mapping["metadata"].items():
        value = row.get(spec["source"])
        if value not in (None, ""):
            meta[target] = value
    if not inp:
        errors.append("no input values")
    split = None
    if mapping.get("split"):
        split = str(row.get(mapping["split"]) or "").strip().lower() or None
    elif meta.get("split"):
        split = str(meta.pop("split")).strip().lower() or None
    if split and split not in SPLITS:
        errors.append(f"invalid split '{split}' (expected {', '.join(SPLITS)})")
        split = None
    external_id = str(row.get(mapping["id"]) or "").strip() if mapping.get("id") else ""
    return {"external_id": external_id or None, "input": inp, "reference": ref, "metadata": meta, "split": split,
            "validation_errors": errors}, errors


def import_version(session: Session, *, workspace_id: str, dataset_id: str | None, dataset_name: str, task_type: str,
                   filename: str, data: bytes, fields: list[dict[str, Any]], description: str | None = None,
                   evaluation: dict[str, Any] | None = None, instruction: str | None = None,
                   require_reference: bool = False, deduplicate: bool = True,
                   split: str | None = None) -> dict[str, Any]:
    ws = workspaces.resolve(session, workspace_id)
    parsed = importers.parse_content(filename, data)
    mapping = importers.field_map(fields)
    if task_type not in importers.TASK_TYPES:
        raise DatasetError("Unknown task type")
    if split is not None and split not in SPLITS:
        raise DatasetError(f"split must be one of {', '.join(SPLITS)}")
    ds = None
    if dataset_id:
        ds = _get_dataset(session, dataset_id, ws.id)
        if ds.task_type != task_type:
            raise DatasetError(f"Dataset task type is {ds.task_type}; create a new dataset to change the task type")
    effective_task = ds.task_type if ds else task_type
    eval_cfg = {**default_evaluation(effective_task), **(evaluation or {})}
    method = eval_cfg.get("method", "none")
    if method not in EVALUATION_METHODS:
        raise DatasetError("Unknown evaluation method")
    schema = {
        "task_type": effective_task,
        "fields": {"input": mapping["input"], "reference": mapping["reference"], "metadata": mapping["metadata"]},
        "required_reference": bool(require_reference),
        "evaluation": eval_cfg,
        "instruction": instruction or DEFAULT_INSTRUCTIONS.get(effective_task, ""),
    }
    # Validate every row before creating a dataset/version. A fully rejected file must not leave an
    # empty container behind; a partial import keeps the valid rows and the per-row error report.
    seen: set[str] = set()
    prepared: list[dict[str, Any]] = []
    imported, rejected, duplicate = 0, 0, 0
    errors: list[dict[str, Any]] = []
    for index, row in enumerate(parsed["rows"], start=1):
        rec, row_errors = _row_record(row, mapping, schema)
        if split and not rec["split"]:
            rec["split"] = split
        if not row_errors:
            digest = _canonical_hash({"input": rec["input"], "reference": rec["reference"], "metadata": rec["metadata"]})
            if deduplicate and digest in seen:
                duplicate += 1
                row_errors.append("duplicate of an earlier row in this file")
            else:
                seen.add(digest)
                rec["content_hash"] = digest
        if row_errors:
            rejected += 1
            if len(errors) < MAX_ERRORS_STORED:
                errors.append({"row": index, "errors": row_errors, "sample": {k: str(v)[:200] for k, v in row.items() if v not in (None, "")}})
            continue
        prepared.append(rec)
        imported += 1
    if imported == 0:
        sample = "; ".join(f"row {e['row']}: {', '.join(e['errors'])}" for e in errors[:3])
        detail = f"No rows were accepted; no dataset or version was created. {rejected} of {parsed['row_count']} rows were rejected."
        if sample:
            detail += f" First errors: {sample}"
        raise DatasetError(detail)
    if ds is None:
        ds = create_dataset(session, ws.id, dataset_name or Path(filename).stem, task_type, description)
    v = new_version(session, ds, schema, {
        "kind": parsed["format"], "filename": Path(filename).name[:500], "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(), "imported_at": utcnow().isoformat(), "mapping": fields,
    })
    for rec in prepared:
        session.add(DatasetRecord(version_id=v.id, external_id=rec["external_id"], input=rec["input"], reference=rec["reference"],
                                  metadata_json=rec["metadata"], split=rec["split"], content_hash=rec["content_hash"]))
    v.record_count = imported
    v.stats = {"imported": imported, "rejected": rejected, "duplicates": duplicate, "source_rows": parsed["row_count"]}
    v.status = "ready"
    imp = DatasetImport(dataset_id=ds.id, version_id=v.id, filename=Path(filename).name[:500], format=parsed["format"],
                        size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                        status="completed" if rejected == 0 else "completed_with_rejections",
                        total_rows=parsed["row_count"], imported_rows=imported, rejected_rows=rejected,
                        mapping={"fields": fields}, errors=errors)
    session.add(imp)
    ds.updated_at = utcnow()
    audit(session, "dataset.import", "dataset_version", v.id, dataset_id=ds.id, imported=imported, rejected=rejected,
          duplicate=duplicate, format=parsed["format"])
    session.flush()
    return {"dataset_id": ds.id, "version_id": v.id, "import_id": imp.id, "imported": imported, "rejected": rejected,
            "duplicates": duplicate, "total_rows": parsed["row_count"], "errors": errors,
            "status": imp.status, "version": v.version}


def records_page(session: Session, v: DatasetVersion, *, split: str | None = None, search: str = "",
                 limit: int = 100, offset: int = 0) -> dict[str, Any]:
    rows = session.scalars(select(DatasetRecord).where(DatasetRecord.version_id == v.id).order_by(DatasetRecord.id)).all()
    if split:
        rows = [r for r in rows if r.split == split]
    if search:
        q = search.lower()
        rows = [r for r in rows if q in json.dumps({"i": r.input, "r": r.reference, "m": r.metadata_json}, ensure_ascii=False).lower()]
    total = len(rows)
    limit = max(1, min(int(limit), 1000))
    offset = max(0, int(offset))
    return {"total": total, "limit": limit, "offset": offset, "records": [record_row(r) for r in rows[offset:offset + limit]]}


def record_row(r: DatasetRecord) -> dict[str, Any]:
    return {"id": r.id, "version_id": r.version_id, "external_id": r.external_id, "input": r.input, "reference": r.reference,
            "metadata": r.metadata_json, "split": r.split, "validation_errors": r.validation_errors,
            "content_hash": r.content_hash, "created_at": r.created_at.isoformat()}


def update_record(session: Session, v: DatasetVersion, record_id: str, data: dict[str, Any]) -> DatasetRecord:
    require_draft(v)
    r = session.get(DatasetRecord, record_id)
    if r is None or r.version_id != v.id:
        raise DatasetError("Record not found in this version")
    if "input" in data and isinstance(data["input"], dict):
        r.input = data["input"]
    if "reference" in data and isinstance(data["reference"], dict):
        r.reference = data["reference"]
    if "metadata" in data and isinstance(data["metadata"], dict):
        r.metadata_json = data["metadata"]
    if "split" in data:
        if data["split"] not in (None, "", *SPLITS):
            raise DatasetError("Invalid split")
        r.split = data["split"] or None
    r.content_hash = _canonical_hash({"input": r.input, "reference": r.reference, "metadata": r.metadata_json})
    audit(session, "dataset.record_update", "dataset_record", r.id, version_id=v.id)
    return r


def bulk_update(session: Session, v: DatasetVersion, updates: list[dict[str, Any]]) -> int:
    require_draft(v)
    n = 0
    for u in updates:
        rid = u.get("record_id")
        if not rid:
            continue
        r = session.get(DatasetRecord, rid)
        if r is None or r.version_id != v.id:
            continue
        if "split" in u:
            if u["split"] not in (None, "", *SPLITS):
                raise DatasetError("Invalid split")
            r.split = u["split"] or None
        if isinstance(u.get("metadata"), dict):
            r.metadata_json = {**r.metadata_json, **u["metadata"]}
        n += 1
    audit(session, "dataset.bulk_update", "dataset_version", v.id, records=n)
    return n


def _allocate(n: int, ratios: dict[str, float]) -> dict[str, int]:
    total = sum(ratios.values())
    if total <= 0:
        raise DatasetError("Split ratios must sum to a positive number")
    norm = {k: v / total for k, v in ratios.items()}
    counts = {k: int(n * r) for k, r in norm.items()}
    rest = n - sum(counts.values())
    order = sorted(norm, key=lambda k: norm[k], reverse=True)
    for i in range(rest):
        counts[order[i % len(order)]] += 1
    return counts


def assign_splits(session: Session, v: DatasetVersion, *, strategy: str = "random", seed: int = 1234,
                  ratios: dict[str, float] | None = None, stratify_by: str | None = None,
                  assignments: list[dict[str, str]] | None = None) -> dict[str, Any]:
    require_draft(v)
    recs = list(session.scalars(select(DatasetRecord).where(DatasetRecord.version_id == v.id)))
    if not recs:
        raise DatasetError("This version has no records")
    if strategy == "manual":
        if not assignments:
            raise DatasetError("Manual splitting needs a list of record_id/split assignments")
        by_id = {r.id: r for r in recs}
        for a in assignments:
            r = by_id.get(a.get("record_id", ""))
            if r is None:
                raise DatasetError(f"Record {a.get('record_id')} is not in this version")
            if a.get("split") not in SPLITS:
                raise DatasetError("Invalid split")
            r.split = a["split"]
        counts = Counter(r.split for r in recs)
    elif strategy in ("random", "stratified"):
        rat = ratios or DEFAULT_RATIOS
        if not rat or any(k not in SPLITS for k in rat) or any(float(x) < 0 for x in rat.values()):
            raise DatasetError(f"Ratios must use the splits {', '.join(SPLITS)} with non-negative values")
        rng = random.Random(seed)
        if strategy == "stratified":
            groups: dict[str, list[DatasetRecord]] = defaultdict(list)
            for r in recs:
                key = str((r.metadata_json or {}).get(stratify_by or "category") or "unassigned")
                groups[key].append(r)
            for group in groups.values():
                order = list(group)
                rng.shuffle(order)
                counts = _allocate(len(order), rat)
                pos = 0
                for split, n in counts.items():
                    for r in order[pos:pos + n]:
                        r.split = split
                    pos += n
        else:
            order = list(recs)
            rng.shuffle(order)
            counts = _allocate(len(order), rat)
            pos = 0
            for split, n in counts.items():
                for r in order[pos:pos + n]:
                    r.split = split
                pos += n
        counts = Counter(r.split for r in recs)
    else:
        raise DatasetError("strategy must be random, stratified or manual")
    v.split_config = {"strategy": strategy, "seed": seed, "ratios": ratios or DEFAULT_RATIOS,
                      "stratify_by": stratify_by, "assigned_at": utcnow().isoformat(), "counts": dict(counts)}
    v.stats = {**(v.stats or {}), "splits": dict(counts)}
    audit(session, "dataset.splits", "dataset_version", v.id, strategy=strategy, seed=seed, counts=dict(counts))
    return version_stats(v)


def set_review_status(session: Session, v: DatasetVersion, record_ids: list[str], status: str,
                      note: str | None = None) -> dict[str, Any]:
    if v.status == "frozen":
        raise DatasetError("Frozen versions are immutable; create a new version to change review status")
    if status not in VERIFICATION_STATUSES:
        raise DatasetError(f"Unknown verification status; use one of {', '.join(VERIFICATION_STATUSES)}")
    if not record_ids:
        raise DatasetError("Select at least one record to review")
    changed = 0
    for rid in dict.fromkeys(record_ids):
        r = session.get(DatasetRecord, rid)
        if r is None or r.version_id != v.id:
            raise DatasetError(f"Record {rid} is not in this version")
        meta = dict(r.metadata_json or {})
        meta["verification_status"] = status
        meta["review_status"] = "approved" if status == APPROVED else (
            "rejected" if status == "rejected" else "pending_human_review")
        if note:
            meta["review_note"] = str(note)[:2000]
        meta["reviewed_at"] = utcnow().isoformat()
        r.metadata_json = meta
        r.content_hash = _canonical_hash({"input": r.input, "reference": r.reference, "metadata": r.metadata_json})
        changed += 1
    v.stats = {**(v.stats or {}), "review": {status: changed, "at": utcnow().isoformat()}}
    audit(session, "dataset.review_status", "dataset_version", v.id, status=status, records=changed)
    return {"updated": changed, "status": status}


def _approval_gate(recs: list[DatasetRecord]) -> None:
    declared = [r for r in recs if (r.metadata_json or {}).get("verification_status")]
    if not declared:
        return  # legacy datasets predate the status field
    statuses = Counter(str((r.metadata_json or {}).get("verification_status") or "missing") for r in recs)
    blocked = {k: n for k, n in statuses.items() if k != APPROVED}
    if blocked:
        detail = ", ".join(f"{k}={n}" for k, n in sorted(blocked.items()))
        raise DatasetError(
            "Cannot freeze: only questions approved for benchmarking may enter an official benchmark "
            f"({detail}). Approve or reject every record first; rejected records must be removed in a new version.")


def freeze(session: Session, v: DatasetVersion) -> DatasetVersion:
    if v.status == "frozen":
        return v
    if v.record_count == 0:
        raise DatasetError("Cannot freeze an empty version")
    recs = list(session.scalars(select(DatasetRecord).where(DatasetRecord.version_id == v.id)))
    if not recs:
        raise DatasetError("Cannot freeze an empty version")
    _approval_gate(recs)
    if any(r.split is None for r in recs):
        assign_splits(session, v, strategy="random", seed=1234)
    v.status = "frozen"
    v.frozen_at = utcnow()
    v.stats = {**(v.stats or {}), "frozen": True, "records": len(recs),
               "splits": dict(Counter(r.split for r in recs))}
    audit(session, "dataset.freeze", "dataset_version", v.id, records=len(recs))
    return v


def compute_stats(session: Session, v: DatasetVersion) -> dict[str, Any]:
    recs = list(session.scalars(select(DatasetRecord).where(DatasetRecord.version_id == v.id)))
    hashes = Counter(r.content_hash for r in recs if r.content_hash)
    categories = Counter(str((r.metadata_json or {}).get("category") or "unspecified") for r in recs)
    difficulty = Counter(str((r.metadata_json or {}).get("difficulty") or "unrated") for r in recs)
    missing_ref = sum(1 for r in recs if not r.reference)
    errs = sum(1 for r in recs if r.validation_errors)
    return {"records": len(recs), "splits": dict(Counter(r.split or "unassigned" for r in recs)),
            "categories": dict(categories), "difficulty": dict(difficulty),
            "missing_reference": missing_ref, "records_with_validation_errors": errs,
            "duplicate_hashes": sum(1 for c in hashes.values() if c > 1),
            "mean_input_chars": round(sum(len(json.dumps(r.input, ensure_ascii=False)) for r in recs) / len(recs), 1) if recs else 0}


def delete_dataset(session: Session, ds: Dataset) -> None:
    vids = [v.id for v in session.scalars(select(DatasetVersion).where(DatasetVersion.dataset_id == ds.id))]
    if vids:
        used = session.scalar(select(Experiment.id).where(Experiment.dataset_version_id.in_(vids)).limit(1))
        if used:
            raise DatasetError("This dataset is used by an experiment; archive it instead of deleting it")
    audit(session, "dataset.delete", "dataset", ds.id, name=ds.name)
    session.delete(ds)


def delete_version(session: Session, v: DatasetVersion) -> None:
    if v.status == "frozen":
        raise DatasetError("Frozen versions are immutable; retire them instead")
    if session.scalar(select(Experiment.id).where(Experiment.dataset_version_id == v.id).limit(1)):
        raise DatasetError("This version is used by an experiment")
    audit(session, "dataset.version_delete", "dataset_version", v.id)
    session.delete(v)


def duplicate_dataset(session: Session, ds: Dataset, workspace_id: str, name: str | None = None) -> Dataset:
    ws = workspaces.resolve(session, workspace_id)
    nd = create_dataset(session, ws.id, name or f"{ds.name} (copy)", ds.task_type, ds.description)
    latest = session.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == ds.id).order_by(DatasetVersion.version.desc()))
    if latest:
        nv = new_version(session, nd, dict(latest.schema_json or {}), {
            "kind": "duplicate", "source_dataset_id": ds.id, "source_version_id": latest.id,
            "duplicated_at": utcnow().isoformat()})
        nv.split_config = dict(latest.split_config or {})
        for r in session.scalars(select(DatasetRecord).where(DatasetRecord.version_id == latest.id)):
            session.add(DatasetRecord(version_id=nv.id, external_id=r.external_id, input=dict(r.input or {}),
                                      reference=dict(r.reference or {}), metadata_json=dict(r.metadata_json or {}),
                                      split=r.split, validation_errors=list(r.validation_errors or []),
                                      content_hash=r.content_hash))
        nv.record_count = latest.record_count
        nv.status = "ready"
        nv.stats = {**(latest.stats or {}), "duplicated_from": latest.id}
    audit(session, "dataset.duplicate", "dataset", nd.id, source=ds.id)
    return nd
