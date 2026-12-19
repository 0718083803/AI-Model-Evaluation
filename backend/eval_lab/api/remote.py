"""Local API for preparing remote cloud bundles and importing their results.

Nothing here listens on a public interface and no inference endpoint is exposed. The
bundle is downloaded by the user, run in Kaggle, and the result file is uploaded back.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_session
from ..orm import Experiment, audit
from ..platform import remote_bench, workspaces
from .common import bad, not_found, row

router = APIRouter(prefix="/api/remote")


def _ws(s: Session, workspace_id: str | None) -> workspaces.Workspace:
    try:
        return workspaces.resolve(s, workspace_id)
    except workspaces.WorkspaceError as e:
        raise bad(str(e)) from e


def _run(s: Session, eid: str, workspace_id: str | None) -> Experiment:
    ws = _ws(s, workspace_id)
    exp = s.get(Experiment, eid)
    if exp is None or exp.mode != remote_bench.REMOTE_MODE or exp.workspace_id != ws.id:
        raise not_found("Remote run")
    return exp


@router.get("/models")
def remote_models() -> dict[str, Any]:
    return {
        "models": remote_bench.catalog(),
        "notes": [
            "Models are loaded in the cloud notebook from these pinned official repositories.",
            "Gated models require accepting the licence and adding a Hugging Face read token in Kaggle Secrets.",
            "Remote model entries in Models are identities only; they are not installed on this computer.",
        ],
    }


class PrepareIn(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    description: str | None = None
    workspace_id: str | None = None
    dataset_version_id: str
    split: str = "test"
    model_keys: list[str] = Field(min_length=1, max_length=4)
    record_ids: list[str] = Field(default_factory=list, max_length=50000)
    repeats: int = Field(1, ge=1, le=20)
    generation: dict[str, Any] = {}
    evaluation: dict[str, Any] | None = None
    system_prompt: str | None = None
    blind: bool = False
    vary_seed_per_repeat: bool = False
    timeout_s: float | None = None


@router.get("/runs")
def list_runs(workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, workspace_id or None)
    return {"workspace_id": ws.id, "runs": remote_bench.list_runs(s, ws.id)}


@router.post("/runs")
def prepare_run(body: PrepareIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        exp = remote_bench.prepare(s, body.model_dump())
    except remote_bench.RemoteBenchError as e:
        raise bad(str(e)) from e
    bundle = exp.config["bundle"]
    return {
        "id": exp.id, "name": exp.name, "status": exp.status,
        "bundle_id": bundle["id"], "bundle_sha256": bundle["sha256"],
        "question_count": bundle["question_count"], "models": bundle["models"],
        "download_url": f"/api/remote/runs/{exp.id}/bundle",
        "next": [
            "Download the bundle and upload it privately to the Kaggle notebook.",
            "Import each model's result JSONL with POST /api/remote/runs/{id}/import.",
        ],
    }


@router.get("/runs/{eid}")
def run_detail(eid: str, workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    exp = _run(s, eid, workspace_id or None)
    return {
        "experiment": row(exp, {"config"}),
        "config": exp.config,
        "models": [{
            "experiment_model_id": m.id,
            "key": (m.model_snapshot or {}).get("remote_key"),
            "name": (m.model_snapshot or {}).get("name"),
            "repo_id": (m.model_snapshot or {}).get("repo_id"),
            "revision": (m.model_snapshot or {}).get("revision"),
            "status": m.status,
            "runtime_info": m.runtime_info,
        } for m in exp.models],
    }


@router.get("/runs/{eid}/bundle")
def download_bundle(eid: str, workspace_id: str = "", s: Session = Depends(get_session)) -> Response:
    exp = _run(s, eid, workspace_id or None)
    try:
        content = remote_bench.get_run_bundle(exp)
    except remote_bench.RemoteBenchError as e:
        raise bad(str(e)) from e
    audit(s, "remote_bundle.download", "experiment", exp.id,
          sha256=exp.config.get("bundle", {}).get("sha256"))
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in exp.name)[:60]
    return Response(content=content, media_type="application/x-ndjson",
                    headers={"Content-Disposition": f'attachment; filename="{safe}_bundle.jsonl"',
                             "Cache-Control": "no-store"})


class ImportIn(BaseModel):
    results_jsonl: str = Field(min_length=1, max_length=remote_bench.MAX_RESULTS_CHARS)


@router.post("/runs/{eid}/import")
def import_results(eid: str, body: ImportIn, workspace_id: str = "",
                   s: Session = Depends(get_session)) -> dict[str, Any]:
    exp = _run(s, eid, workspace_id or None)
    try:
        return remote_bench.import_results(s, exp, body.results_jsonl)
    except remote_bench.RemoteBenchError as e:
        raise bad(str(e)) from e
