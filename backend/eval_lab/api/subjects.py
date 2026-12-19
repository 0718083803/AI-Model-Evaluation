from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_session
from ..platform import subjects, workspaces
from .common import bad, not_found

router = APIRouter(prefix="/api/subject-benchmarks")


@router.get("")
def list_subjects(workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        return subjects.list_subject_cards(s, workspace_id)
    except workspaces.WorkspaceError as e:
        raise bad(str(e)) from e


@router.get("/{subject}")
def get_subject(subject: str, workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        data = subjects.subject_detail(s, workspace_id, subject)
    except workspaces.WorkspaceError as e:
        raise bad(str(e)) from e
    if data is None:
        raise not_found("Subject")
    return data
