from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_session, utcnow
from ..evaluation import runner
from ..evaluation.scoring import LEADERBOARDS, collect, experiment_summary, leaderboards
from ..evaluation.templates import DIMENSIONS, new_scoring_profile, new_template_version
from ..jobs import request_cancel, submit
from ..orm import (
    CriterionScore, EvaluationResult, Experiment, GenericEvaluation, GenericResponse, ModelResponse,
    PromptTemplate, ScoringProfile, audit,
)
from ..platform import exporting as platform_export
from ..platform import generic_experiments, generic_scoring, workspaces
from ..reports import export
from .common import bad, not_found, row

router = APIRouter(prefix="/api")


def _ws(s: Session, workspace_id: str | None) -> "workspaces.Workspace":
    try:
        return workspaces.resolve(s, workspace_id)
    except workspaces.WorkspaceError as e:
        raise bad(str(e)) from e


def _owner_id(s: Session, workspace_id: str | None) -> str:
    """Legacy rows without an owner belong to the default (education) workspace."""
    return workspace_id or workspaces.default_workspace(s).id


def _experiment_in_ws(s: Session, eid: str, workspace_id: str | None) -> Experiment:
    ws = _ws(s, workspace_id)
    e = s.get(Experiment, eid)
    if e is None or _owner_id(s, e.workspace_id) != ws.id:
        raise not_found("Experiment")
    return e


def _response_in_ws(s: Session, r: ModelResponse | GenericResponse, workspace_id: str | None) -> Experiment:
    e = s.get(Experiment, r.experiment_id)
    ws = _ws(s, workspace_id)
    if e is None or _owner_id(s, e.workspace_id) != ws.id:
        raise not_found("Response")
    return e


@router.get("/prompt-templates")
def templates(s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return [row(t) for t in s.scalars(select(PromptTemplate).order_by(PromptTemplate.name, PromptTemplate.version))]


class TemplateIn(BaseModel):
    name: str
    mode: str | None = None
    system_prompt: str
    user_template: str


@router.post("/prompt-templates")
def create_template(body: TemplateIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    data = body.model_dump()
    if data["mode"] == "nexora_integrated":  # legacy client value
        data["mode"] = "education_integrated"
    if data["mode"] and data["mode"] not in ("model_only", "education_integrated"):
        raise bad("mode must be model_only or education_integrated")
    if "{question}" not in body.user_template:
        raise bad("user_template must contain {question}")
    return row(new_template_version(s, body.name, data))


@router.get("/scoring-profiles")
def scoring_profiles(s: Session = Depends(get_session)) -> dict[str, Any]:
    return {"dimensions": DIMENSIONS, "profiles": [row(p) for p in s.scalars(select(ScoringProfile).order_by(ScoringProfile.name, ScoringProfile.version))]}


class ScoringIn(BaseModel):
    name: str
    weights: dict[str, float]


@router.post("/scoring-profiles")
def create_scoring(body: ScoringIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        return row(new_scoring_profile(s, body.name, body.weights))
    except ValueError as e:
        raise bad(str(e)) from e


# ---------------------------------------------------------------- experiments
@router.get("/experiments")
def list_experiments(workspace_id: str = "", task_type: str = "", kind: str = "",
                     s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    ws = _ws(s, workspace_id)
    out = []
    for e in s.scalars(select(Experiment).order_by(Experiment.created_at.desc())):
        ek = "dataset" if e.dataset_version_id else "benchmark"
        if _owner_id(s, e.workspace_id) != ws.id:
            continue
        if task_type and e.task_type != task_type:
            continue
        if kind and ek != kind:
            continue
        d = row(e, {"config"})
        d["kind"] = ek
        d["models"] = [{"id": m.id, "name": m.blind_label if e.config.get("blind") else m.model_snapshot.get("name"),
                        "status": m.status} for m in e.models]
        d["prompt_template"] = (e.config.get("prompt_template") or {}).get("name")
        d["judge"] = (e.config.get("judge") or {}).get("name")
        out.append(d)
    return out


class ExperimentIn(BaseModel):
    name: str
    description: str | None = None
    workspace_id: str | None = None
    model_ids: list[str]
    # benchmark experiments (curriculum benchmark suites)
    benchmark_version_ids: list[str] = []
    benchmark_weights: dict[str, float] | None = None
    prompt_template_id: str | None = None
    scoring_profile_id: str | None = None
    retrieval_k: int = 3
    output_formats: list[str] | None = None
    # dataset (universal) experiments
    dataset_version_id: str | None = None
    task_type: str | None = None
    evaluation: dict[str, Any] | None = None
    system_prompt: str | None = None
    blind: bool = False
    external_consent: bool = False

    split: str = "test"
    judge_provider_id: str | None = None
    second_judge_provider_id: str | None = None
    generation: dict[str, Any] = {}
    repeats: int = 1
    vary_seed_per_repeat: bool = False
    timeout_s: float | None = None
    measure_hardware: bool = True
    start: bool = True


@router.post("/experiments")
def create_experiment(body: ExperimentIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    data = body.model_dump()
    if body.dataset_version_id:
        try:
            exp = generic_experiments.create_experiment(s, data)
            job_id = generic_experiments.start_experiment(s, exp.id) if body.start else None
        except generic_experiments.GenericExperimentError as e:
            raise bad(str(e)) from e
        return {"id": exp.id, "job_id": job_id, "kind": "dataset"}
    if not body.benchmark_version_ids or not body.prompt_template_id:
        raise bad("Benchmark experiments need benchmark_version_ids and prompt_template_id; "
                  "dataset experiments need dataset_version_id")
    ws = _ws(s, body.workspace_id)
    data["workspace_id"] = ws.id
    if body.judge_provider_id is None:
        data.pop("judge_provider_id")
    if body.second_judge_provider_id is None:
        data.pop("second_judge_provider_id")
    try:
        exp = runner.create_experiment(s, data)
        job_id = runner.start_experiment(s, exp.id) if body.start else None
    except runner.ExperimentError as e:
        raise bad(str(e)) from e
    return {"id": exp.id, "job_id": job_id, "kind": "benchmark"}


def _generic_exp(eid: str, s: Session) -> Experiment | None:
    e = s.get(Experiment, eid)
    return e if e is not None and e.dataset_version_id else None


@router.post("/experiments/{eid}/start")
def start(eid: str, workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    _experiment_in_ws(s, eid, workspace_id or None)
    try:
        if _generic_exp(eid, s):
            return {"job_id": generic_experiments.start_experiment(s, eid)}
        return {"job_id": runner.start_experiment(s, eid)}
    except (runner.ExperimentError, generic_experiments.GenericExperimentError) as e:
        raise bad(str(e)) from e


@router.post("/experiments/{eid}/cancel")
def cancel(eid: str, workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    e = _experiment_in_ws(s, eid, workspace_id or None)
    if not e.job_id:
        raise not_found("Running experiment")
    ok = request_cancel(e.job_id)
    if ok:
        e.status = "cancelled"
    return {"cancel_requested": ok, "note": "Completed responses are kept; use Start to resume."}


@router.get("/experiments/{eid}")
def summary(eid: str, reveal_hidden: bool = False, workspace_id: str = "",
            s: Session = Depends(get_session)) -> dict[str, Any]:
    e = _experiment_in_ws(s, eid, workspace_id or None)
    if e.dataset_version_id:
        if reveal_hidden:
            audit(s, "experiment.reveal_identity", "experiment", eid)
        out = generic_scoring.summary(s, e, reveal=reveal_hidden)
    else:
        out = experiment_summary(s, e)
    out["job_id"] = e.job_id
    return out


@router.get("/experiments/{eid}/responses")
def responses(eid: str, reveal_hidden: bool = False, model: str = "", outcome: str = "", subject: str = "",
              needs_review: bool | None = None, review_status: str = "", category: str = "", difficulty: str = "",
              workspace_id: str = "", s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    e = _experiment_in_ws(s, eid, workspace_id or None)
    if e.dataset_version_id:
        if reveal_hidden:
            audit(s, "experiment.reveal_identity", "experiment", eid)
        rows = generic_scoring.collect(s, e, reveal=reveal_hidden)
        if model:
            rows = [r for r in rows if r["experiment_model_id"] == model]
        if outcome:
            rows = [r for r in rows if r["outcome"] == outcome]
        if category:
            rows = [r for r in rows if r["category"] == category]
        if difficulty:
            rows = [r for r in rows if r["difficulty"] == difficulty]
        if needs_review is not None:
            rows = [r for r in rows if bool(r["needs_human_review"]) == needs_review]
        if review_status:
            rows = [r for r in rows if r["review_status"] == review_status]
        return rows
    if reveal_hidden:
        audit(s, "experiment.reveal_hidden_test", "experiment", eid)
    rows = collect(s, e)
    if model:
        rows = [r for r in rows if r["experiment_model_id"] == model]
    if outcome:
        rows = [r for r in rows if r["outcome"] == outcome]
    if subject:
        rows = [r for r in rows if r["subject"] == subject]
    if needs_review is not None:
        rows = [r for r in rows if bool(r["needs_human_review"]) == needs_review]
    if review_status:
        rows = [r for r in rows if r["review_status"] == review_status]
    for r in rows:
        r["hidden"] = r["split"] == "test" and not reveal_hidden
        if r["hidden"]:
            r["question_text"] = "[hidden test question — reveal to inspect]"
            r["response_text"] = None
            r["explanation"] = None
    return rows


@router.get("/responses/{rid}")
def response_detail(rid: str, reveal_hidden: bool = False, workspace_id: str = "",
                    s: Session = Depends(get_session)) -> dict[str, Any]:
    if rid.startswith("gresp_"):
        r = s.get(GenericResponse, rid)
        if not r:
            raise not_found("Response")
        _response_in_ws(s, r, workspace_id or None)
        exp = s.get(Experiment, r.experiment_id)
        from ..orm import DatasetRecord, ExperimentModel

        em = s.get(ExperimentModel, r.experiment_model_id)
        rec = s.get(DatasetRecord, r.dataset_record_id)
        blind = bool(exp and exp.config.get("blind")) and not reveal_hidden
        if reveal_hidden and exp and exp.config.get("blind"):
            audit(s, "response.reveal_identity", "generic_response", rid)
        evs = []
        for ev in s.scalars(select(GenericEvaluation).where(GenericEvaluation.response_id == rid).order_by(GenericEvaluation.created_at)):
            evs.append(row(ev))
        out = row(r)
        out["model"] = None if blind or em is None else em.model_snapshot.get("name")
        out["model_id"] = None if blind or em is None else em.model_id
        out["blind_label"] = em.blind_label if em else None
        out["identity_hidden"] = blind
        return {"kind": "dataset", "response": out, "record": row(rec) if rec else None,
                "input": rec.input if rec else None, "reference": rec.reference if rec else None,
                "metadata": rec.metadata_json if rec else None, "split": rec.split if rec else None,
                "evaluations": evs}
    r = s.get(ModelResponse, rid)
    if not r:
        raise not_found("Response")
    _response_in_ws(s, r, workspace_id or None)
    from ..orm import BenchmarkQuestion

    bq = s.get(BenchmarkQuestion, r.benchmark_question_id)
    evs = []
    for ev in s.scalars(select(EvaluationResult).where(EvaluationResult.response_id == rid).order_by(EvaluationResult.created_at)):
        d = row(ev)
        d["criteria"] = [row(c) for c in s.scalars(select(CriterionScore).where(CriterionScore.evaluation_id == ev.id))]
        evs.append(d)
    audit(s, "response.inspect", "model_response", rid, split=bq.split if bq else None)
    return {"kind": "benchmark", "response": row(r), "question": bq.snapshot if bq else None, "split": bq.split if bq else None, "evaluations": evs}


class HumanMarkIn(BaseModel):
    score: float
    comment: str | None = None
    criteria: list[dict[str, Any]] | None = None
    calibration: bool = False


@router.post("/responses/{rid}/human-mark")
def human_mark(rid: str, body: HumanMarkIn, workspace_id: str = "",
               s: Session = Depends(get_session)) -> dict[str, Any]:
    if rid.startswith("gresp_"):
        r = s.get(GenericResponse, rid)
        if not r:
            raise not_found("Response")
        _response_in_ws(s, r, workspace_id or None)
    else:
        r = s.get(ModelResponse, rid)
        if not r:
            raise not_found("Response")
        _response_in_ws(s, r, workspace_id or None)
    try:
        if rid.startswith("gresp_"):
            return row(generic_experiments.human_mark(s, rid, body.score, body.comment, calibration=body.calibration))
        return row(runner.human_mark(s, rid, body.score, body.comment, body.criteria, body.calibration))
    except (runner.ExperimentError, generic_experiments.GenericExperimentError) as e:
        raise bad(str(e)) from e


REVIEW_STATUSES = ("pending", "accepted", "rejected", "needs_correction")


class ReviewIn(BaseModel):
    status: str
    comment: str | None = None


@router.post("/responses/{rid}/review")
def review(rid: str, body: ReviewIn, workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    """Set the human-review status only. The model's score is intentionally untouched."""
    if body.status not in REVIEW_STATUSES:
        raise bad(f"status must be one of {', '.join(REVIEW_STATUSES)}")
    if rid.startswith("gresp_"):
        r = s.get(GenericResponse, rid)
        if not r:
            raise not_found("Response")
        _response_in_ws(s, r, workspace_id or None)
        try:
            return row(generic_experiments.review_status(s, rid, body.status, body.comment))
        except generic_experiments.GenericExperimentError as e:
            raise bad(str(e)) from e
    r = s.get(ModelResponse, rid)
    if not r:
        raise not_found("Response")
    _response_in_ws(s, r, workspace_id or None)
    r.review_status = body.status
    r.review_comment = body.comment
    r.reviewed_at = utcnow() if body.status != "pending" else None
    audit(s, "response.review", "model_response", rid, status=body.status)
    s.flush()
    return row(r)


class RejudgeIn(BaseModel):
    judge_provider_id: str | None = None
    outcomes: list[str] | None = None


@router.post("/experiments/{eid}/rejudge")
def rejudge(eid: str, body: RejudgeIn, workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    e = _experiment_in_ws(s, eid, workspace_id or None)
    if e.dataset_version_id:
        if body.judge_provider_id and body.judge_provider_id != e.judge_provider_id:
            raise bad("A dataset experiment's judge is fixed at creation. Duplicate the experiment to change it.")
        try:
            return {"job_id": generic_experiments.rejudge_experiment(s, e, body.outcomes)}
        except generic_experiments.GenericExperimentError as err:
            raise bad(str(err)) from err
    return {"job_id": submit("experiments.rejudge", {"experiment_id": eid, **body.model_dump()}, resource_key="judge")}


@router.post("/experiments/{eid}/duplicate")
def duplicate(eid: str, body: dict[str, Any] | None = None, workspace_id: str = "",
              s: Session = Depends(get_session)) -> dict[str, Any]:
    e = _experiment_in_ws(s, eid, workspace_id or None)
    if not e.dataset_version_id:
        raise bad("Duplicating benchmark experiments is not supported; create a new experiment from the benchmark.")
    try:
        new = generic_experiments.duplicate_experiment(s, e, (body or {}).get("name"))
    except generic_experiments.GenericExperimentError as err:
        raise bad(str(err)) from err
    return {"id": new.id}


@router.get("/judge/agreement")
def agreement(judge_provider_id: str | None = None, workspace_id: str = "",
              s: Session = Depends(get_session)) -> dict[str, Any]:
    ws = _ws(s, workspace_id)
    return runner.judge_agreement(s, judge_provider_id, workspace_id=ws.id)


@router.get("/experiments/{eid}/comparison")
def generic_comparison(eid: str, reveal_hidden: bool = False, workspace_id: str = "",
                       s: Session = Depends(get_session)) -> dict[str, Any]:
    e = _experiment_in_ws(s, eid, workspace_id or None)
    if not e.dataset_version_id:
        raise bad("This comparison view is for dataset experiments; use /api/compare for benchmark experiments")
    if reveal_hidden and e.config.get("blind"):
        audit(s, "experiment.reveal_identity", "experiment", eid)
    return generic_scoring.comparison(s, e, reveal=reveal_hidden)


@router.get("/experiments/{eid}/export.{fmt}")
def export_exp(eid: str, fmt: str, include_hidden: bool = False, workspace_id: str = "",
               s: Session = Depends(get_session)) -> Response:
    e = _experiment_in_ws(s, eid, workspace_id or None)
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in e.name)[:60]
    if include_hidden:
        audit(s, "experiment.export_with_hidden", "experiment", eid, fmt=fmt)
    if e.dataset_version_id:
        try:
            body, media_type, filename = platform_export.experiment_export(s, e, fmt, reveal=include_hidden)
        except platform_export.ExportUnavailable as err:
            raise bad(str(err)) from err
        return Response(content=body, media_type=media_type,
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    if fmt == "csv":
        return PlainTextResponse(export.to_csv(s, e, include_hidden), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{safe}.csv"'})
    if fmt == "json":
        return Response(export.to_json(s, e, include_hidden), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{safe}.json"'})
    if fmt == "html":
        return HTMLResponse(export.to_html(s, e), headers={"Content-Disposition": f'inline; filename="{safe}.html"'})
    raise bad("fmt must be csv, json, jsonl, xlsx, pdf, md or html")


@router.get("/leaderboards")
def boards() -> list[dict[str, str]]:
    return [{"id": k, "title": t, "metric": m} for k, (t, m) in LEADERBOARDS.items()]


@router.get("/leaderboards/{board}")
def board(board: str, workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    if board not in LEADERBOARDS:
        raise not_found("Leaderboard")
    ws = _ws(s, workspace_id)
    return leaderboards(s, board, workspace_id=ws.id)


@router.get("/compare")
def compare(experiment_ids: str, workspace_id: str = "", s: Session = Depends(get_session)) -> dict[str, Any]:
    """Question-by-question comparison across models within one benchmark experiment."""
    ids = [x for x in experiment_ids.split(",") if x]
    exps = [_experiment_in_ws(s, i, workspace_id or None) for i in ids]
    if any(e.dataset_version_id for e in exps):
        raise bad("Dataset experiments use /api/experiments/{id}/comparison")
    table: dict[str, dict[str, Any]] = {}
    models: dict[str, str] = {}
    for e in exps:
        for r in collect(s, e):
            key = r["question_id"]
            col = f"{e.name} · {r['model_name']}"
            models[col] = col
            t = table.setdefault(key, {"question_id": key, "subject": r["subject"], "question_type": r["question_type"],
                                       "marks": r["marks"], "hidden": r["split"] == "test",
                                       "question_text": "[hidden test question]" if r["split"] == "test" else r["question_text"], "cells": {}})
            cell = t["cells"].setdefault(col, {"scores": [], "outcomes": [], "response_ids": []})
            cell["scores"].append(r["score"])
            cell["outcomes"].append(r["outcome"])
            cell["response_ids"].append(r["response_id"])
    return {"columns": list(models), "rows": list(table.values())}
