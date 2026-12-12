from __future__ import annotations

from collections import Counter
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..benchmarks import service as svc
from ..db import get_session
from ..orm import BenchmarkSuite, BenchmarkVersion
from ..platform import workspaces
from .common import bad, not_found, row

router = APIRouter(prefix="/api/benchmarks")


def _ws(s: Session, workspace_id: str | None) -> "workspaces.Workspace":
    try:
        return workspaces.resolve(s, workspace_id)
    except workspaces.WorkspaceError as e:
        raise bad(str(e)) from e


def _owner_id(s: Session, workspace_id: str | None) -> str:
    """Legacy rows without an owner belong to the default (education) workspace."""
    return workspace_id or workspaces.default_workspace(s).id


def _suite_in_ws(s: Session, suite_id: str, workspace_id: str | None) -> BenchmarkSuite:
    ws = _ws(s, workspace_id)
    sui = s.get(BenchmarkSuite, suite_id)
    if sui is None or _owner_id(s, sui.workspace_id) != ws.id:
        raise not_found("Benchmark")
    return sui


def _version_in_ws(s: Session, vid: str, workspace_id: str | None) -> BenchmarkVersion:
    v = s.get(BenchmarkVersion, vid)
    if v is None:
        raise not_found("Benchmark version")
    _suite_in_ws(s, v.suite_id, workspace_id)
    return v


def _suite_out(sui: BenchmarkSuite) -> dict[str, Any]:
    d = row(sui)
    d["versions"] = [{**row(v), "n_items": len(v.items), "split_counts": dict(Counter(i.split for i in v.items))}
                     for v in sui.versions]
    return d


@router.get("")
def suites(workspace_id: str = "", s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    ws = _ws(s, workspace_id)
    return [_suite_out(x) for x in s.scalars(select(BenchmarkSuite).order_by(BenchmarkSuite.name))
            if _owner_id(s, x.workspace_id) == ws.id]


class SuiteIn(BaseModel):
    name: str
    description: str | None = None
    purpose: str = "formal"
    category: str = "mixed"  # synthetic_textbook | exam_paper | mixed
    workspace_id: str | None = None


@router.post("")
def create(body: SuiteIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    if body.purpose not in ("formal", "exploratory"):
        raise bad("purpose must be formal or exploratory")
    ws = _ws(s, body.workspace_id)
    try:
        return _suite_out(svc.create_suite(s, body.name, body.description, body.purpose, body.category,
                                           workspace_id=ws.id))
    except svc.BenchmarkError as e:
        raise bad(str(e)) from e


@router.get("/versions/{vid}")
def version(vid: str, reveal_hidden: bool = False, workspace_id: str = "",
            s: Session = Depends(get_session)) -> dict[str, Any]:
    v = _version_in_ws(s, vid, workspace_id or None)
    suite = s.get(BenchmarkSuite, v.suite_id)
    return {**row(v), "suite": row(suite), "items": svc.version_items_view(s, vid, reveal_hidden)}


class VersionPatch(BaseModel):
    description: str | None = None
    marking_rules: dict[str, Any] | None = None
    purpose: str | None = None


@router.patch("/versions/{vid}")
def patch_version(vid: str, body: VersionPatch, workspace_id: str = "",
                  s: Session = Depends(get_session)) -> dict[str, Any]:
    _version_in_ws(s, vid, workspace_id or None)
    try:
        v = svc._draft(s, vid)
    except svc.BenchmarkError as e:
        raise bad(str(e)) from e
    for k, val in body.model_dump(exclude_none=True).items():
        setattr(v, k, val)
    return row(v)


class IdsIn(BaseModel):
    question_ids: list[str]


def _wrap(fn, *a):  # noqa: ANN001, ANN002
    try:
        return fn(*a)
    except svc.BenchmarkError as e:
        raise bad(str(e)) from e


@router.post("/versions/{vid}/questions")
def add(vid: str, body: IdsIn, workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    _version_in_ws(s, vid, workspace_id or None)
    return _wrap(svc.add_questions, s, vid, body.question_ids)


@router.post("/versions/{vid}/questions/remove")
def remove(vid: str, body: IdsIn, workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    _version_in_ws(s, vid, workspace_id or None)
    return {"removed": _wrap(svc.remove_questions, s, vid, body.question_ids)}


class SplitIn(BaseModel):
    seed: int = 1234
    dev: float = 0.2
    validation: float = 0.2
    test: float = 0.6


@router.post("/versions/{vid}/splits")
def splits(vid: str, body: SplitIn, workspace_id: str = "",
           s: Session = Depends(get_session)) -> dict[str, Any]:
    _version_in_ws(s, vid, workspace_id or None)
    return _wrap(svc.assign_splits, s, vid, body.seed, {"dev": body.dev, "validation": body.validation, "test": body.test})


@router.post("/versions/{vid}/publish")
def publish(vid: str, workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    _version_in_ws(s, vid, workspace_id or None)
    return _wrap(svc.publish, s, vid)


@router.post("/versions/{vid}/retire")
def retire(vid: str, workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    _version_in_ws(s, vid, workspace_id or None)
    _wrap(svc.retire, s, vid)
    return {"retired": True}


class NewVersionIn(BaseModel):
    copy_from: str | None = None
    purpose: str | None = None


@router.post("/{suite_id}/versions")
def new_version(suite_id: str, body: NewVersionIn, workspace_id: str = "",
                s: Session = Depends(get_session)) -> dict[str, Any]:
    _suite_in_ws(s, suite_id, workspace_id or None)
    return row(_wrap(svc.new_version, s, suite_id, body.copy_from, body.purpose))
