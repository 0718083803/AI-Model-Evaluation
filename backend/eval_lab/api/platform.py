"""Workspaces, universal datasets, dataset analytics, exports and generic review endpoints."""
from __future__ import annotations

import base64
import binascii
import json
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_session, utcnow
from ..evaluation.scoring import effective_evaluation
from ..orm import (
    Dataset, DatasetImport, DatasetRecord, DatasetVersion, EvaluationResult, Experiment,
    ExperimentModel, GenericEvaluation, GenericResponse, ModelResponse, Workspace, audit,
)
from ..platform import dataset_service, exporting, generic_experiments, generic_scoring, importers, reporting, workspaces
from .common import bad, not_found, row

router = APIRouter(prefix="/api")

WORKSPACE_ERRORS = (workspaces.WorkspaceError, dataset_service.DatasetError, importers.ImportFormatError,
                    generic_experiments.GenericExperimentError, exporting.ExportUnavailable)


def _ws(s: Session, workspace_id: str | None) -> Workspace:
    try:
        return workspaces.resolve(s, workspace_id)
    except workspaces.WorkspaceError as e:
        raise bad(str(e)) from e


def _dataset_in_ws(s: Session, dataset_id: str, ws: Workspace) -> Dataset:
    ds = s.get(Dataset, dataset_id)
    if ds is None or ds.workspace_id != ws.id:
        raise not_found("Dataset")
    return ds


def _version_in_ws(s: Session, version_id: str, workspace_id: str | None) -> DatasetVersion:
    ws = _ws(s, workspace_id)
    v = s.get(DatasetVersion, version_id)
    if v is None:
        raise not_found("Dataset version")
    ds = s.get(Dataset, v.dataset_id)
    if ds is None or ds.workspace_id != ws.id:
        raise not_found("Dataset version")
    return v


def _experiment_in_ws(s: Session, experiment_id: str, workspace_id: str | None) -> Experiment:
    ws = _ws(s, workspace_id)
    exp = s.get(Experiment, experiment_id)
    if exp is None:
        raise not_found("Experiment")
    owner = exp.workspace_id or workspaces.default_workspace(s).id
    if owner != ws.id:
        raise not_found("Experiment")
    return exp


# ---------------------------------------------------------------- workspaces
class WorkspaceIn(BaseModel):
    name: str
    description: str | None = None
    kind: str = "general"
    settings: dict[str, Any] = Field(default_factory=dict)


class WorkspacePatch(BaseModel):
    name: str | None = None
    description: str | None = None
    settings: dict[str, Any] | None = None


@router.get("/workspaces")
def list_workspaces(include_archived: bool = False, s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    q = select(Workspace).order_by(Workspace.is_default.desc(), Workspace.name)
    out = []
    for ws in s.scalars(q):
        if ws.archived_at is not None and not include_archived:
            continue
        d = row(ws)
        d["counts"] = workspaces.counts(s, ws)
        out.append(d)
    return out


@router.post("/workspaces")
def create_workspace(body: WorkspaceIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        ws = workspaces.create(s, body.name, body.description, body.kind, body.settings)
    except workspaces.WorkspaceError as e:
        raise bad(str(e)) from e
    return {**row(ws), "counts": workspaces.counts(s, ws)}


@router.get("/workspaces/{wid}")
def get_workspace(wid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = s.get(Workspace, wid)
    if ws is None:
        raise not_found("Workspace")
    return {**row(ws), "counts": workspaces.counts(s, ws)}


@router.patch("/workspaces/{wid}")
def patch_workspace(wid: str, body: WorkspacePatch, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = s.get(Workspace, wid)
    if ws is None:
        raise not_found("Workspace")
    try:
        workspaces.update(s, ws, body.model_dump(exclude_none=True))
    except workspaces.WorkspaceError as e:
        raise bad(str(e)) from e
    return {**row(ws), "counts": workspaces.counts(s, ws)}


class DuplicateIn(BaseModel):
    name: str | None = None
    include_datasets: bool = True


@router.post("/workspaces/{wid}/duplicate")
def duplicate_workspace(wid: str, body: DuplicateIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = s.get(Workspace, wid)
    if ws is None:
        raise not_found("Workspace")
    try:
        copy = workspaces.duplicate(s, ws, body.name, body.include_datasets)
    except workspaces.WorkspaceError as e:
        raise bad(str(e)) from e
    return {**row(copy), "counts": workspaces.counts(s, copy)}


@router.post("/workspaces/{wid}/archive")
def archive_workspace(wid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = s.get(Workspace, wid)
    if ws is None:
        raise not_found("Workspace")
    try:
        workspaces.archive(s, ws)
    except workspaces.WorkspaceError as e:
        raise bad(str(e)) from e
    return row(ws)


@router.delete("/workspaces/{wid}")
def delete_workspace(wid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = s.get(Workspace, wid)
    if ws is None:
        raise not_found("Workspace")
    try:
        workspaces.delete(s, ws)
    except workspaces.WorkspaceError as e:
        raise bad(str(e)) from e
    return {"deleted": wid}


@router.get("/workspaces/{wid}/analytics")
def analytics(wid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = s.get(Workspace, wid)
    if ws is None:
        raise not_found("Workspace")
    return generic_scoring.workspace_analytics(s, ws)


# ---------------------------------------------------------------- datasets
@router.get("/datasets")
def list_datasets(workspace_id: str | None = None, include_archived: bool = False, search: str = "",
                  task_type: str = "", s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    ws = _ws(s, workspace_id)
    q = select(Dataset).where(Dataset.workspace_id == ws.id).order_by(Dataset.updated_at.desc())
    if not include_archived:
        q = q.where(Dataset.archived_at.is_(None))
    if task_type:
        q = q.where(Dataset.task_type == task_type)
    out = []
    for ds in s.scalars(q):
        if search and search.lower() not in ds.name.lower() and search.lower() not in (ds.description or "").lower():
            continue
        d = dataset_service.dataset_stats(s, ds)
        d.pop("versions", None)
        out.append(d)
    return out


class DatasetIn(BaseModel):
    workspace_id: str | None = None
    name: str
    description: str | None = None
    task_type: str = "qa"


@router.post("/datasets")
def create_dataset(body: DatasetIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, body.workspace_id)
    try:
        ds = dataset_service.create_dataset(s, ws.id, body.name, body.task_type, body.description)
    except dataset_service.DatasetError as e:
        raise bad(str(e)) from e
    return dataset_service.dataset_stats(s, ds)


class DatasetPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    task_type: str | None = None


@router.patch("/datasets/{did}")
def patch_dataset(did: str, body: DatasetPatch, workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, workspace_id)
    ds = _dataset_in_ws(s, did, ws)
    try:
        dataset_service.update_dataset(s, ds, body.model_dump(exclude_none=True))
    except dataset_service.DatasetError as e:
        raise bad(str(e)) from e
    return dataset_service.dataset_stats(s, ds)


@router.get("/datasets/{did}")
def get_dataset(did: str, workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, workspace_id)
    ds = _dataset_in_ws(s, did, ws)
    return dataset_service.dataset_stats(s, ds)


@router.delete("/datasets/{did}")
def delete_dataset(did: str, workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, workspace_id)
    ds = _dataset_in_ws(s, did, ws)
    try:
        dataset_service.delete_dataset(s, ds)
    except dataset_service.DatasetError as e:
        raise bad(str(e)) from e
    return {"deleted": did}


@router.post("/datasets/{did}/archive")
def archive_dataset(did: str, workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, workspace_id)
    ds = _dataset_in_ws(s, did, ws)
    ds.archived_at = utcnow()
    audit(s, "dataset.archive", "dataset", ds.id)
    return dataset_service.dataset_stats(s, ds)


class DatasetDuplicateIn(BaseModel):
    name: str | None = None
    workspace_id: str | None = None


@router.post("/datasets/{did}/duplicate")
def duplicate_dataset(did: str, body: DatasetDuplicateIn, workspace_id: str | None = None,
                      s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, workspace_id)
    ds = _dataset_in_ws(s, did, ws)
    target = _ws(s, body.workspace_id) if body.workspace_id else ws
    try:
        nd = dataset_service.duplicate_dataset(s, ds, target.id, body.name)
    except dataset_service.DatasetError as e:
        raise bad(str(e)) from e
    return dataset_service.dataset_stats(s, nd)


@router.post("/datasets/{did}/versions")
def create_version(did: str, workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, workspace_id)
    ds = _dataset_in_ws(s, did, ws)
    v = dataset_service.new_version(s, ds)
    return dataset_service.version_stats(v)


@router.get("/dataset-versions/{vid}")
def get_version(vid: str, workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    v = _version_in_ws(s, vid, workspace_id)
    ds = s.get(Dataset, v.dataset_id)
    d = dataset_service.version_stats(v)
    d["dataset_name"] = ds.name
    d["workspace_id"] = ds.workspace_id
    d["computed_stats"] = dataset_service.compute_stats(s, v)
    return d


class SchemaIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    schema_data: dict[str, Any] = Field(alias="schema")


@router.patch("/dataset-versions/{vid}/schema")
def patch_schema(vid: str, body: SchemaIn, workspace_id: str | None = None,
                 s: Session = Depends(get_session)) -> dict[str, Any]:
    v = _version_in_ws(s, vid, workspace_id)
    try:
        dataset_service.require_draft(v)
    except dataset_service.DatasetError as e:
        raise bad(str(e)) from e
    v.schema_json = body.schema_data
    audit(s, "dataset.schema_update", "dataset_version", v.id)
    return dataset_service.version_stats(v)


@router.get("/dataset-versions/{vid}/records")
def list_records(vid: str, split: str = "", search: str = "", limit: int = 100, offset: int = 0,
                 workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    v = _version_in_ws(s, vid, workspace_id)
    return dataset_service.records_page(s, v, split=split or None, search=search, limit=limit, offset=offset)


class RecordPatch(BaseModel):
    input: dict[str, Any] | None = None
    reference: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None
    split: str | None = None


@router.patch("/dataset-records/{rid}")
def patch_record(rid: str, body: RecordPatch, workspace_id: str | None = None,
                 s: Session = Depends(get_session)) -> dict[str, Any]:
    rec = s.get(DatasetRecord, rid)
    if rec is None:
        raise not_found("Record")
    v = _version_in_ws(s, rec.version_id, workspace_id)
    try:
        dataset_service.update_record(s, v, rid, body.model_dump(exclude_none=False))
    except dataset_service.DatasetError as e:
        raise bad(str(e)) from e
    return dataset_service.record_row(rec)


class BulkIn(BaseModel):
    updates: list[dict[str, Any]]


class ReviewIn(BaseModel):
    record_ids: list[str]
    status: str
    note: str | None = None


@router.post("/dataset-versions/{vid}/review")
def review_records(vid: str, body: ReviewIn, workspace_id: str | None = None,
                   s: Session = Depends(get_session)) -> dict[str, Any]:
    v = _version_in_ws(s, vid, workspace_id)
    try:
        return dataset_service.set_review_status(s, v, body.record_ids, body.status, body.note)
    except dataset_service.DatasetError as e:
        raise bad(str(e)) from e


@router.post("/dataset-versions/{vid}/bulk-update")
def bulk_update(vid: str, body: BulkIn, workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    v = _version_in_ws(s, vid, workspace_id)
    try:
        n = dataset_service.bulk_update(s, v, body.updates)
    except dataset_service.DatasetError as e:
        raise bad(str(e)) from e
    return {"updated": n}


class SplitIn(BaseModel):
    strategy: str = "random"
    seed: int = 1234
    ratios: dict[str, float] | None = None
    stratify_by: str | None = "category"
    assignments: list[dict[str, str]] | None = None


@router.post("/dataset-versions/{vid}/splits")
def splits(vid: str, body: SplitIn, workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    v = _version_in_ws(s, vid, workspace_id)
    try:
        return dataset_service.assign_splits(s, v, strategy=body.strategy, seed=body.seed, ratios=body.ratios,
                                             stratify_by=body.stratify_by, assignments=body.assignments)
    except dataset_service.DatasetError as e:
        raise bad(str(e)) from e


@router.post("/dataset-versions/{vid}/freeze")
def freeze(vid: str, workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    v = _version_in_ws(s, vid, workspace_id)
    try:
        return dataset_service.version_stats(dataset_service.freeze(s, v))
    except dataset_service.DatasetError as e:
        raise bad(str(e)) from e


@router.delete("/dataset-versions/{vid}")
def delete_version(vid: str, workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    v = _version_in_ws(s, vid, workspace_id)
    try:
        dataset_service.delete_version(s, v)
    except dataset_service.DatasetError as e:
        raise bad(str(e)) from e
    return {"deleted": vid}


@router.get("/dataset-versions/{vid}/export.{fmt}")
def export_dataset(vid: str, fmt: str, workspace_id: str | None = None, s: Session = Depends(get_session)) -> Response:
    v = _version_in_ws(s, vid, workspace_id)
    try:
        data, media, filename = exporting.dataset_export(s, v, fmt)
    except exporting.ExportUnavailable as e:
        raise bad(str(e)) from e
    if isinstance(data, str):
        return PlainTextResponse(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# ---------------------------------------------------------------- imports
class PreviewIn(BaseModel):
    filename: str
    content_base64: str | None = None
    content_text: str | None = None
    task_type: str = "qa"


def _decode(body: PreviewIn) -> bytes:
    try:
        if body.content_base64:
            if len(body.content_base64) > 14 * 1024 * 1024:
                raise bad("Encoded upload is too large")
            return base64.b64decode(body.content_base64, validate=True)
        if body.content_text is not None:
            if len(body.content_text) > 10 * 1024 * 1024:
                raise bad("Uploaded text is too large (limit 10 MB)")
            return body.content_text.encode("utf-8")
    except (binascii.Error, ValueError) as e:
        raise bad(f"Could not decode uploaded content: {e}") from e
    raise bad("Provide content_base64 (binary) or content_text")


@router.post("/datasets/import/preview")
def import_preview(body: PreviewIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    data = _decode(body)
    try:
        p = importers.preview(body.filename, data)
    except importers.ImportFormatError as e:
        raise bad(str(e)) from e
    p["suggested_fields"] = importers.suggest_fields(p["columns"], body.task_type)
    return p


class ImportIn(PreviewIn):
    workspace_id: str | None = None
    dataset_id: str | None = None
    dataset_name: str = "Imported dataset"
    description: str | None = None
    fields: list[dict[str, Any]]
    evaluation: dict[str, Any] | None = None
    instruction: str | None = None
    require_reference: bool = False
    deduplicate: bool = True
    split: str | None = None


@router.post("/datasets/import")
def import_dataset(body: ImportIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, body.workspace_id)
    data = _decode(body)
    try:
        return dataset_service.import_version(
            s, workspace_id=ws.id, dataset_id=body.dataset_id, dataset_name=body.dataset_name,
            task_type=body.task_type, filename=body.filename, data=data, fields=body.fields,
            description=body.description, evaluation=body.evaluation, instruction=body.instruction,
            require_reference=body.require_reference, deduplicate=body.deduplicate, split=body.split,
        )
    except (dataset_service.DatasetError, importers.ImportFormatError) as e:
        raise bad(str(e)) from e


class ManualIn(BaseModel):
    workspace_id: str | None = None
    dataset_id: str | None = None
    dataset_name: str = "Manual dataset"
    description: str | None = None
    task_type: str = "qa"
    records: list[dict[str, Any]]
    fields: list[dict[str, Any]]
    evaluation: dict[str, Any] | None = None
    instruction: str | None = None
    require_reference: bool = False
    deduplicate: bool = False


@router.post("/datasets/manual")
def manual_import(body: ManualIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, body.workspace_id)
    if not body.records:
        raise bad("Add at least one record")
    data = json.dumps(body.records, ensure_ascii=False).encode("utf-8")
    try:
        return dataset_service.import_version(
            s, workspace_id=ws.id, dataset_id=body.dataset_id, dataset_name=body.dataset_name,
            task_type=body.task_type, filename="manual.json", data=data, fields=body.fields,
            description=body.description, evaluation=body.evaluation, instruction=body.instruction,
            require_reference=body.require_reference, deduplicate=body.deduplicate,
        )
    except (dataset_service.DatasetError, importers.ImportFormatError) as e:
        raise bad(str(e)) from e


@router.get("/datasets/{did}/imports")
def import_history(did: str, workspace_id: str | None = None, s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    ws = _ws(s, workspace_id)
    ds = _dataset_in_ws(s, did, ws)
    return [row(i) for i in s.scalars(select(DatasetImport).where(DatasetImport.dataset_id == ds.id).order_by(DatasetImport.created_at.desc()))]


@router.get("/dataset-imports/{iid}/errors.csv")
def import_errors(iid: str, workspace_id: str | None = None, s: Session = Depends(get_session)) -> Response:
    imp = s.get(DatasetImport, iid)
    if imp is None:
        raise not_found("Import")
    _dataset_in_ws(s, imp.dataset_id, _ws(s, workspace_id))
    rows = []
    for e in imp.errors or []:
        rows.append({"row": e.get("row"), "errors": "; ".join(e.get("errors") or []),
                     **{f"sample.{k}": v for k, v in (e.get("sample") or {}).items()}})
    text = exporting.rows_to_csv(rows)
    audit(s, "dataset.import_errors_export", "dataset_import", iid)
    return PlainTextResponse(text, media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="import-{iid}-errors.csv"'})


# ---------------------------------------------------------------- review & analytics
@router.get("/human-review")
def human_review(workspace_id: str | None = None, limit: int = 100, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, workspace_id)
    out = []
    exps = {e.id: e for e in s.scalars(select(Experiment).where(Experiment.workspace_id == ws.id))}
    gre = list(s.scalars(select(GenericResponse).where(
        GenericResponse.experiment_id.in_(list(exps)),
        GenericResponse.review_status.in_(["pending", "needs_correction"]),
    ).order_by(GenericResponse.created_at.desc()).limit(limit))) if exps else []
    for r in gre:
        exp = exps.get(r.experiment_id)
        ev = s.scalar(select(GenericEvaluation).where(GenericEvaluation.response_id == r.id,
                                                      GenericEvaluation.role == "primary", GenericEvaluation.is_current.is_(True)))
        em = s.get(ExperimentModel, r.experiment_model_id)
        blind = bool(exp and exp.config.get("blind"))
        out.append({"kind": "dataset", "response_id": r.id, "experiment_id": r.experiment_id,
                    "experiment_name": exp.name if exp else None,
                    "model": (em.blind_label if blind else em.model_snapshot.get("name")) if em else None,
                    "blind_label": em.blind_label if em else None, "identity_hidden": blind,
                    "outcome": ev.outcome if ev else "evaluation_failure",
                    "score": ev.score if ev else None, "max_score": ev.max_score if ev else None,
                    "needs_human_review": ev.needs_human_review if ev else True,
                    "review_status": r.review_status, "response_text": r.response_text,
                    "created_at": r.created_at.isoformat()})
    # Legacy benchmark responses awaiting review
    legacy = s.scalars(select(ModelResponse).where(ModelResponse.review_status.in_(["pending", "needs_correction"]))
                       .order_by(ModelResponse.created_at.desc()).limit(max(0, limit - len(out)))).all()
    for r in legacy:
        exp = s.get(Experiment, r.experiment_id)
        if exp is None or exp.workspace_id != ws.id:
            continue
        em = s.get(ExperimentModel, r.experiment_model_id)
        evs = list(s.scalars(select(EvaluationResult).where(EvaluationResult.response_id == r.id)))
        ev = effective_evaluation(evs)
        out.append({"kind": "benchmark", "response_id": r.id, "experiment_id": r.experiment_id,
                    "experiment_name": exp.name if exp else None, "model": em.model_snapshot.get("name") if em else None,
                    "blind_label": em.blind_label if em else None, "identity_hidden": False,
                    "outcome": ev.outcome if ev else "evaluation_failure",
                    "score": ev.score if ev else None, "max_score": ev.max_score if ev else None,
                    "needs_human_review": ev.needs_human_review if ev else True,
                    "review_status": r.review_status, "response_text": r.response_text,
                    "created_at": r.created_at.isoformat()})
    return {"items": out, "note": "Review status is separate from the model score. Blind mode hides identities in the UI."}


@router.get("/generic-responses/{rid}")
def generic_response(rid: str, reveal: bool = False, workspace_id: str | None = None,
                     s: Session = Depends(get_session)) -> dict[str, Any]:
    r = s.get(GenericResponse, rid)
    if r is None:
        raise not_found("Response")
    exp = _experiment_in_ws(s, r.experiment_id, workspace_id)
    em = s.get(ExperimentModel, r.experiment_model_id)
    rec = s.get(DatasetRecord, r.dataset_record_id)
    blind = bool(exp and exp.config.get("blind")) and not reveal
    if reveal and exp and exp.config.get("blind"):
        audit(s, "experiment.reveal_blind", "experiment", exp.id)
    evs = []
    for ev in s.scalars(select(GenericEvaluation).where(GenericEvaluation.response_id == rid).order_by(GenericEvaluation.created_at)):
        evs.append(row(ev))
    d = {"response": row(r), "model": {"id": em.id if em else None, "name": None if blind else (em.model_snapshot.get("name") if em else None),
                                       "blind_label": em.blind_label if em else None, "identity_hidden": blind},
         "experiment": {"id": exp.id, "name": exp.name, "task_type": exp.task_type, "split": exp.split,
                        "blind": bool(exp.config.get("blind")), "evaluation": exp.evaluation_config} if exp else None,
         "record": {"id": rec.id, "external_id": rec.external_id, "input": rec.input, "reference": rec.reference,
                    "metadata": rec.metadata_json, "split": rec.split} if rec else None,
         "evaluations": evs}
    return d


class ReviewBody(BaseModel):
    status: str
    comment: str | None = None
    score: float | None = None
    reviewer: str | None = None
    calibration: bool = False


@router.post("/generic-responses/{rid}/review")
def generic_review(rid: str, body: ReviewBody, workspace_id: str | None = None,
                   s: Session = Depends(get_session)) -> dict[str, Any]:
    resp = s.get(GenericResponse, rid)
    if resp is None:
        raise not_found("Response")
    _experiment_in_ws(s, resp.experiment_id, workspace_id)
    try:
        if body.score is None:
            r = generic_experiments.review_status(s, rid, body.status, body.comment)
            return row(r)
        r, ev = generic_experiments.review_with_mark(
            s, rid, body.status, body.comment, body.score, body.reviewer, body.calibration)
    except generic_experiments.GenericExperimentError as e:
        raise bad(str(e)) from e
    return {**row(r), "human_evaluation": row(ev) if ev else None}


class HumanScoreIn(BaseModel):
    score: float
    comment: str | None = None
    reviewer: str | None = None
    calibration: bool = False


@router.post("/generic-responses/{rid}/human-mark")
def generic_human_mark(rid: str, body: HumanScoreIn, workspace_id: str | None = None,
                       s: Session = Depends(get_session)) -> dict[str, Any]:
    resp = s.get(GenericResponse, rid)
    if resp is None:
        raise not_found("Response")
    _experiment_in_ws(s, resp.experiment_id, workspace_id)
    try:
        ev = generic_experiments.human_mark(s, rid, body.score, body.comment, body.reviewer, body.calibration)
    except generic_experiments.GenericExperimentError as e:
        raise bad(str(e)) from e
    return row(ev)


@router.get("/platform/overview")
def platform_overview(workspace_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, workspace_id)
    return {"workspace": row(ws), "analytics": generic_scoring.workspace_analytics(s, ws),
            "counts": workspaces.counts(s, ws)}
