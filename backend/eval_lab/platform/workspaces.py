"""Workspace lifecycle and isolation helpers."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import utcnow
from ..orm import BenchmarkSuite, Dataset, DatasetRecord, DatasetVersion, Experiment, Workspace, audit

SLUG_RE = re.compile(r"[^a-z0-9]+")


class WorkspaceError(ValueError):
    pass


def slugify(name: str) -> str:
    s = SLUG_RE.sub("-", name.strip().lower()).strip("-")[:60]
    return s or "workspace"


def _unique_slug(session: Session, base: str) -> str:
    slug, n = base, 2
    while session.scalar(select(Workspace.id).where(Workspace.slug == slug)):
        slug = f"{base}-{n}"
        n += 1
    return slug


def default_workspace(session: Session) -> Workspace:
    ws = session.scalar(select(Workspace).where(Workspace.is_default.is_(True)))
    if ws is None:
        ws = session.scalar(select(Workspace).where(Workspace.slug == "education"))
    if ws is None:
        ws = session.scalar(select(Workspace).where(Workspace.slug == "nexora"))
    if ws is None:
        ws = Workspace(name="Education Workspace", slug="education", kind="education", is_default=True,
                       description="Zimbabwean secondary-school evaluation workspace.")
        session.add(ws)
        session.flush()
    if ws.kind == "nexora":
        ws.kind = "education"
    return ws


def resolve(session: Session, workspace_id: str | None, *, allow_archived: bool = False) -> Workspace:
    if not workspace_id:
        return default_workspace(session)
    ws = session.get(Workspace, workspace_id)
    if ws is None:
        raise WorkspaceError("Workspace not found")
    if ws.archived_at is not None and not allow_archived:
        raise WorkspaceError("Workspace is archived")
    return ws


def create(session: Session, name: str, description: str | None = None, kind: str = "general",
           settings: dict[str, Any] | None = None) -> Workspace:
    name = name.strip()
    if not name:
        raise WorkspaceError("Workspace name is required")
    if len(name) > 200:
        raise WorkspaceError("Workspace name is too long")
    if kind == "nexora":
        kind = "education"  # legacy client value
    if kind not in ("general", "education"):
        raise WorkspaceError("kind must be general or education")
    if session.scalar(select(Workspace.id).where(func.lower(Workspace.name) == name.lower())):
        raise WorkspaceError("A workspace with this name already exists")
    ws = Workspace(name=name, slug=_unique_slug(session, slugify(name)), description=description, kind=kind,
                   settings=settings or {})
    session.add(ws)
    session.flush()
    audit(session, "workspace.create", "workspace", ws.id, name=name)
    return ws


def update(session: Session, ws: Workspace, data: dict[str, Any]) -> Workspace:
    if "name" in data and data["name"] is not None:
        name = str(data["name"]).strip()
        if not name:
            raise WorkspaceError("Workspace name is required")
        clash = session.scalar(select(Workspace.id).where(func.lower(Workspace.name) == name.lower(),
                                                         Workspace.id != ws.id))
        if clash:
            raise WorkspaceError("A workspace with this name already exists")
        ws.name = name
    if "description" in data:
        ws.description = data["description"]
    if "settings" in data and isinstance(data["settings"], dict):
        ws.settings = {**(ws.settings or {}), **data["settings"]}
    audit(session, "workspace.update", "workspace", ws.id)
    return ws


def counts(session: Session, ws: Workspace) -> dict[str, int]:
    return {
        "datasets": int(session.scalar(select(func.count(Dataset.id)).where(Dataset.workspace_id == ws.id)) or 0),
        "experiments": int(session.scalar(select(func.count(Experiment.id)).where(Experiment.workspace_id == ws.id)) or 0),
        "benchmark_suites": int(session.scalar(select(func.count(BenchmarkSuite.id)).where(BenchmarkSuite.workspace_id == ws.id)) or 0),
    }


def duplicate(session: Session, ws: Workspace, name: str | None = None, include_datasets: bool = True) -> Workspace:
    new_name = (name or f"{ws.name} (copy)").strip()
    copy = create(session, new_name, ws.description, ws.kind, dict(ws.settings or {}))
    if include_datasets:
        for ds in session.scalars(select(Dataset).where(Dataset.workspace_id == ws.id, Dataset.archived_at.is_(None))):
            nd = Dataset(workspace_id=copy.id, name=ds.name, description=ds.description, task_type=ds.task_type)
            session.add(nd)
            session.flush()
            for v in ds.versions:
                nv = DatasetVersion(dataset_id=nd.id, version=v.version, status="draft", schema_json=dict(v.schema_json or {}),
                                    source={**(v.source or {}), "duplicated_from": v.id, "duplicated_at": utcnow().isoformat()},
                                    split_config=dict(v.split_config or {}), record_count=0)
                session.add(nv)
                session.flush()
                n = 0
                for rec in session.scalars(select(DatasetRecord).where(DatasetRecord.version_id == v.id)):
                    session.add(DatasetRecord(version_id=nv.id, external_id=rec.external_id, input=dict(rec.input or {}),
                                              reference=dict(rec.reference or {}), metadata_json=dict(rec.metadata_json or {}),
                                              split=rec.split, content_hash=rec.content_hash))
                    n += 1
                nv.record_count = n
                nv.stats = {"records": n, "duplicated": True}
    audit(session, "workspace.duplicate", "workspace", copy.id, source=ws.id, datasets=include_datasets)
    return copy


def archive(session: Session, ws: Workspace) -> Workspace:
    if ws.is_default or ws.kind in ("education", "nexora"):
        raise WorkspaceError("The default education workspace cannot be archived")
    ws.archived_at = utcnow()
    audit(session, "workspace.archive", "workspace", ws.id)
    return ws


def delete(session: Session, ws: Workspace) -> None:
    if ws.is_default or ws.kind in ("education", "nexora"):
        raise WorkspaceError("The default education workspace cannot be deleted")
    c = counts(session, ws)
    if any(c.values()):
        raise WorkspaceError(f"Workspace is not empty ({c['datasets']} datasets, {c['experiments']} experiments). "
                             "Archive it instead, or delete its contents first.")
    audit(session, "workspace.delete", "workspace", ws.id, name=ws.name)
    session.delete(ws)
