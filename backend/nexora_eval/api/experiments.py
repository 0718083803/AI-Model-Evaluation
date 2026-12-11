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
from ..orm import CriterionScore, EvaluationResult, Experiment, ModelResponse, PromptTemplate, ScoringProfile, audit
from ..reports import export
from .common import bad, not_found, row

router = APIRouter(prefix="/api")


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
    if body.mode and body.mode not in ("model_only", "nexora_integrated"):
        raise bad("mode must be model_only or nexora_integrated")
    if "{question}" not in body.user_template:
        raise bad("user_template must contain {question}")
    return row(new_template_version(s, body.name, body.model_dump()))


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
def list_experiments(s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    out = []
    for e in s.scalars(select(Experiment).order_by(Experiment.created_at.desc())):
        d = row(e, {"config"})
        d["models"] = [{"id": m.id, "name": m.model_snapshot.get("name"), "status": m.status} for m in e.models]
        d["prompt_template"] = (e.config.get("prompt_template") or {}).get("name")
        d["judge"] = (e.config.get("judge") or {}).get("name")
        out.append(d)
    return out


class ExperimentIn(BaseModel):
    name: str
    description: str | None = None
    model_ids: list[str]
    benchmark_version_ids: list[str]
    benchmark_weights: dict[str, float] | None = None
    split: str = "test"
    prompt_template_id: str
    scoring_profile_id: str | None = None
    judge_provider_id: str | None = None
    second_judge_provider_id: str | None = None
    generation: dict[str, Any] = {}
    repeats: int = 1
    vary_seed_per_repeat: bool = False
    timeout_s: float | None = None
    retrieval_k: int = 3
    measure_hardware: bool = True
    output_formats: list[str] | None = None
    start: bool = True


@router.post("/experiments")
def create_experiment(body: ExperimentIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    data = body.model_dump()
    if body.judge_provider_id is None:
        data.pop("judge_provider_id")
    if body.second_judge_provider_id is None:
        data.pop("second_judge_provider_id")
    try:
        exp = runner.create_experiment(s, data)
        job_id = runner.start_experiment(s, exp.id) if body.start else None
    except runner.ExperimentError as e:
        raise bad(str(e)) from e
    return {"id": exp.id, "job_id": job_id}


@router.post("/experiments/{eid}/start")
def start(eid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        return {"job_id": runner.start_experiment(s, eid)}
    except runner.ExperimentError as e:
        raise bad(str(e)) from e


@router.post("/experiments/{eid}/cancel")
def cancel(eid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    e = s.get(Experiment, eid)
    if not e or not e.job_id:
        raise not_found("Running experiment")
    ok = request_cancel(e.job_id)
    if ok:
        e.status = "cancelled"
    return {"cancel_requested": ok, "note": "Completed responses are kept; use Start to resume."}


@router.get("/experiments/{eid}")
def summary(eid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    e = s.get(Experiment, eid)
    if not e:
        raise not_found("Experiment")
    out = experiment_summary(s, e)
    out["job_id"] = e.job_id
    return out


@router.get("/experiments/{eid}/responses")
def responses(eid: str, reveal_hidden: bool = False, model: str = "", outcome: str = "", subject: str = "",
              needs_review: bool | None = None, review_status: str = "",
              s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    e = s.get(Experiment, eid)
    if not e:
        raise not_found("Experiment")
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
def response_detail(rid: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    r = s.get(ModelResponse, rid)
    if not r:
        raise not_found("Response")
    from ..orm import BenchmarkQuestion

    bq = s.get(BenchmarkQuestion, r.benchmark_question_id)
    evs = []
    for ev in s.scalars(select(EvaluationResult).where(EvaluationResult.response_id == rid).order_by(EvaluationResult.created_at)):
        d = row(ev)
        d["criteria"] = [row(c) for c in s.scalars(select(CriterionScore).where(CriterionScore.evaluation_id == ev.id))]
        evs.append(d)
    audit(s, "response.inspect", "model_response", rid, split=bq.split if bq else None)
    return {"response": row(r), "question": bq.snapshot if bq else None, "split": bq.split if bq else None, "evaluations": evs}


class HumanMarkIn(BaseModel):
    score: float
    comment: str | None = None
    criteria: list[dict[str, Any]] | None = None
    calibration: bool = False


@router.post("/responses/{rid}/human-mark")
def human_mark(rid: str, body: HumanMarkIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    try:
        return row(runner.human_mark(s, rid, body.score, body.comment, body.criteria, body.calibration))
    except runner.ExperimentError as e:
        raise bad(str(e)) from e


REVIEW_STATUSES = ("pending", "accepted", "rejected", "needs_correction")


class ReviewIn(BaseModel):
    status: str
    comment: str | None = None


@router.post("/responses/{rid}/review")
def review(rid: str, body: ReviewIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    """Set the human-review status only. The model's score is intentionally untouched."""
    r = s.get(ModelResponse, rid)
    if not r:
        raise not_found("Response")
    if body.status not in REVIEW_STATUSES:
        raise bad(f"status must be one of {', '.join(REVIEW_STATUSES)}")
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
def rejudge(eid: str, body: RejudgeIn) -> dict[str, Any]:
    return {"job_id": submit("experiments.rejudge", {"experiment_id": eid, **body.model_dump()}, resource_key="judge")}


@router.get("/judge/agreement")
def agreement(judge_provider_id: str | None = None, s: Session = Depends(get_session)) -> dict[str, Any]:
    return runner.judge_agreement(s, judge_provider_id)


@router.get("/experiments/{eid}/export.{fmt}")
def export_exp(eid: str, fmt: str, include_hidden: bool = False, s: Session = Depends(get_session)) -> Response:
    e = s.get(Experiment, eid)
    if not e:
        raise not_found("Experiment")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in e.name)[:60]
    if include_hidden:
        audit(s, "experiment.export_with_hidden", "experiment", eid, fmt=fmt)
    if fmt == "csv":
        return PlainTextResponse(export.to_csv(s, e, include_hidden), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{safe}.csv"'})
    if fmt == "json":
        return Response(export.to_json(s, e, include_hidden), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{safe}.json"'})
    if fmt == "html":
        return HTMLResponse(export.to_html(s, e), headers={"Content-Disposition": f'inline; filename="{safe}.html"'})
    raise bad("fmt must be csv, json or html")


@router.get("/leaderboards")
def boards() -> list[dict[str, str]]:
    return [{"id": k, "title": t, "metric": m} for k, (t, m) in LEADERBOARDS.items()]


@router.get("/leaderboards/{board}")
def board(board: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    if board not in LEADERBOARDS:
        raise not_found("Leaderboard")
    return leaderboards(s, board)


@router.get("/compare")
def compare(experiment_ids: str, s: Session = Depends(get_session)) -> dict[str, Any]:
    """Question-by-question comparison across models within one or more experiments."""
    ids = [x for x in experiment_ids.split(",") if x]
    table: dict[str, dict[str, Any]] = {}
    models: dict[str, str] = {}
    for eid in ids:
        e = s.get(Experiment, eid)
        if not e:
            continue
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
