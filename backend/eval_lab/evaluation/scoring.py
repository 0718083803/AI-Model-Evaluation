"""Aggregation: academic scores, breakdowns, consistency, deployment metrics, leaderboards.

Principles enforced here:
* Responses whose marking is pending/failed are NOT counted as zero or as correct; they are
  reported as 'unscored' with a coverage figure.
* Runtime failures, timeouts and empty answers DO count against academic score (the model
  failed to answer) and are also reported separately.
* Deployment metrics are never mixed into academic scores.
* Leaderboards only rank entries whose tests are comparable.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..orm import (
    BenchmarkQuestion, BenchmarkSuite, BenchmarkVersion, EvaluationResult, Experiment, ExperimentModel, HardwareMeasurement,
    ModelResponse,
)
from .templates import DIMENSIONS

UNSCORED = {"pending_review", "evaluation_failure"}
SCIENCE = {"Biology", "Chemistry", "Physics", "Combined Science", "Agriculture"}
MATHS = {"Mathematics"}


def effective_evaluation(evs: list[EvaluationResult]) -> EvaluationResult | None:
    human = [e for e in evs if e.role == "human" and e.is_current]
    if human:
        return max(human, key=lambda e: e.created_at)
    prim = [e for e in evs if e.role == "primary" and e.is_current]
    return max(prim, key=lambda e: e.created_at) if prim else None


def _pct(a: float, b: float) -> float | None:
    return round(100 * a / b, 2) if b else None


def _median(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 2) if xs else None


def collect(session: Session, exp: Experiment) -> list[dict[str, Any]]:
    """Flat rows: one per response, with the effective evaluation and question snapshot."""
    ems = {em.id: em for em in exp.models}
    bqs = {}
    rows = []
    resps = list(session.scalars(select(ModelResponse).where(ModelResponse.experiment_id == exp.id)))
    evs_by: dict[str, list[EvaluationResult]] = defaultdict(list)
    if resps:
        for ev in session.scalars(select(EvaluationResult).where(EvaluationResult.response_id.in_([r.id for r in resps]))):
            evs_by[ev.response_id].append(ev)
    for r in resps:
        bq = bqs.get(r.benchmark_question_id) or session.get(BenchmarkQuestion, r.benchmark_question_id)
        bqs[r.benchmark_question_id] = bq
        snap = bq.snapshot or {}
        evs = evs_by.get(r.id, [])
        ev = effective_evaluation(evs)
        second = next((e for e in evs if e.role == "second_judge"), None)
        em = ems[r.experiment_model_id]
        rows.append({
            "response_id": r.id, "experiment_model_id": em.id, "model_id": em.model_id, "model_name": em.model_snapshot.get("name"),
            "blind_label": em.blind_label, "benchmark_version_id": bq.version_id, "benchmark_question_id": bq.id,
            "question_id": snap.get("question_id"), "question_number": snap.get("question_number") or snap.get("question_id"),
            "split": bq.split, "repeat": r.repeat_index,
            "subject": snap.get("subject") or "Unspecified", "topic": snap.get("topic") or "Unspecified",
            "difficulty": snap.get("difficulty") or "unrated", "question_type": snap.get("question_type"),
            "question_text": snap.get("question_text"), "marks": snap.get("marks"),
            "response_status": r.status, "response_text": r.response_text, "error": r.error,
            "outcome": ev.outcome if ev else "evaluation_failure", "score": ev.score if ev else None,
            "max_score": (ev.max_score if ev and ev.max_score is not None else snap.get("marks")),
            "method": ev.method if ev else None, "judge_model": ev.judge_model if ev else None,
            "explanation": ev.explanation if ev else None, "needs_human_review": ev.needs_human_review if ev else True,
            "dimension_scores": ev.dimension_scores if ev else {}, "evaluation_id": ev.id if ev else None,
            "second_judge_score": second.score if second else None,
            "ttft_ms": r.ttft_ms, "latency_ms": r.latency_ms, "tokens": r.completion_tokens, "tokens_per_s": r.tokens_per_s,
            "peak_rss_mb": r.peak_rss_mb, "parse_how": (ev.raw or {}).get("how") if ev else None,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "inference_provider": r.inference_provider, "n_ctx": r.n_ctx,
            "generation_settings": r.generation_settings or {}, "real_inference": bool(r.real_inference),
            "review_status": r.review_status or "pending", "review_comment": r.review_comment,
            "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
            "marker_raw": ev.raw if ev else None,
        })
    return rows


def _academic(rows: list[dict[str, Any]], weights: dict[str, float] | None) -> dict[str, Any]:
    scored = [r for r in rows if r["outcome"] not in UNSCORED and r["max_score"]]
    got = sum(r["score"] or 0 for r in scored)
    mx = sum(r["max_score"] for r in scored)
    counts = defaultdict(int)
    for r in rows:
        counts[r["outcome"]] += 1
    dims = {}
    for d in DIMENSIONS:
        vals = [r["dimension_scores"].get(d) for r in scored if r["dimension_scores"].get(d) is not None]
        dims[d] = {"mean": round(statistics.mean(vals), 3) if vals else None, "n": len(vals)}
    composite, used = None, {}
    if weights:
        avail = {d: w for d, w in weights.items() if dims.get(d, {}).get("mean") is not None}
        tw = sum(avail.values())
        if tw:
            composite = round(100 * sum(dims[d]["mean"] * w for d, w in avail.items()) / tw, 2)
            used = {d: round(w / tw, 3) for d, w in avail.items()}
    return {
        "n_responses": len(rows), "n_scored": len(scored), "coverage_pct": _pct(len(scored), len(rows)),
        "marks_awarded": round(got, 2), "marks_available": round(mx, 2), "score_pct": _pct(got, mx),
        "outcomes": dict(counts), "failure_rate_pct": _pct(counts["timeout"] + counts["runtime_failure"], len(rows)),
        "dimensions": dims, "weighted_composite": composite, "weights_used": used,
        "weights_note": "Composite uses only dimensions that were measured; weights are renormalised over those." if weights else None,
    }


def _breakdown(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    groups: dict[str, list] = defaultdict(list)
    for r in rows:
        groups[str(r[key])].append(r)
    out = {}
    for k, rs in sorted(groups.items()):
        scored = [r for r in rs if r["outcome"] not in UNSCORED and r["max_score"]]
        mx = sum(r["max_score"] for r in scored)
        out[k] = {"n": len(rs), "n_scored": len(scored), "score_pct": _pct(sum(r["score"] or 0 for r in scored), mx)}
    return out


def _consistency(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_q: dict[str, list] = defaultdict(list)
    for r in rows:
        by_q[r["benchmark_question_id"]].append(r)
    multi = {q: rs for q, rs in by_q.items() if len(rs) > 1}
    if not multi:
        return {"repeated_questions": 0, "note": "Run with repeats > 1 to measure consistency."}
    same_outcome = sum(1 for rs in multi.values() if len({r["outcome"] for r in rs}) == 1) / len(multi)
    variances = []
    for rs in multi.values():
        sc = [r["score"] / r["max_score"] for r in rs if r["score"] is not None and r["max_score"]]
        if len(sc) > 1:
            variances.append(statistics.pvariance(sc))
    identical = sum(1 for rs in multi.values() if len({(r["response_text"] or "").strip() for r in rs}) == 1) / len(multi)
    fmt = [r for r in rows if r["method"] in ("mcq_exact", "numeric")]
    fmt_ok = sum(1 for r in fmt if r["parse_how"] == "final_answer_line") / len(fmt) if fmt else None
    return {"repeated_questions": len(multi), "outcome_agreement": round(same_outcome, 3),
            "mean_score_variance": round(statistics.mean(variances), 4) if variances else None,
            "identical_text_rate": round(identical, 3), "format_reliability": round(fmt_ok, 3) if fmt_ok is not None else None}


def _deployment(session: Session, em: ExperimentModel, rows: list[dict[str, Any]]) -> dict[str, Any]:
    hw = list(session.scalars(select(HardwareMeasurement).where(HardwareMeasurement.experiment_model_id == em.id)))
    ok = [r for r in rows if r["response_status"] in ("ok", "empty")]
    tps = [r["tokens_per_s"] for r in ok if r["tokens_per_s"]]
    rss = [r["peak_rss_mb"] for r in rows if r["peak_rss_mb"]]
    unavailable = [h.note for h in hw if not h.available]
    return {
        "load_time_ms": em.load_time_ms,
        "median_ttft_ms": _median([r["ttft_ms"] for r in ok]),
        "median_latency_ms": _median([r["latency_ms"] for r in ok]),
        "mean_tokens_per_s": round(statistics.mean(tps), 2) if tps else None,
        "peak_rss_mb": round(max(rss), 1) if rss else None,
        "idle_rss_mb": next((h.value for h in hw if h.metric == "idle_rss"), None),
        "model_file_mb": round((em.model_snapshot.get("size_bytes") or 0) / 1048576, 1) or None,
        "timeouts": sum(1 for r in rows if r["response_status"] == "timeout"),
        "runtime_failures": sum(1 for r in rows if r["response_status"] == "runtime_failure"),
        "crashes": sum(1 for h in hw if h.metric == "crash"),
        "load_status": em.status, "load_error": em.error,
        "unavailable_metrics": unavailable,
        "cpu_usage": None, "cpu_usage_note": "CPU utilisation is not yet sampled.",
    }


def experiment_summary(session: Session, exp: Experiment) -> dict[str, Any]:
    rows = collect(session, exp)
    weights = (exp.config.get("scoring_profile") or {}).get("weights")
    bnames = {}
    for vid in exp.benchmark_version_ids:
        v = session.get(BenchmarkVersion, vid)
        if v:
            suite = session.get(BenchmarkSuite, v.suite_id)
            bnames[vid] = f"{suite.name if suite else '?'} v{v.version}"
    per_model = []
    for em in exp.models:
        rs = [r for r in rows if r["experiment_model_id"] == em.id]
        per_bench = {}
        for vid in exp.benchmark_version_ids:
            per_bench[vid] = {"name": bnames.get(vid), **_academic([r for r in rs if r["benchmark_version_id"] == vid], weights)}
        bw = exp.benchmark_weights or {}
        valid = [(per_bench[v]["score_pct"], bw.get(v, 1.0)) for v in per_bench if per_bench[v]["score_pct"] is not None]
        overall_weighted = round(sum(s * w for s, w in valid) / sum(w for _, w in valid), 2) if valid and sum(w for _, w in valid) else None
        per_model.append({
            "experiment_model_id": em.id, "model_id": em.model_id, "model_name": em.model_snapshot.get("name"),
            "blind_label": em.blind_label, "quantization": em.model_snapshot.get("quantization"),
            "parameter_count": em.model_snapshot.get("parameter_count"), "is_dry_run": em.model_snapshot.get("is_dry_run", False),
            "academic": _academic(rs, weights), "benchmarks": per_bench, "overall_benchmark_weighted_pct": overall_weighted,
            "benchmark_weights": bw,
            "by_subject": _breakdown(rs, "subject"), "by_topic": _breakdown(rs, "topic"),
            "by_difficulty": _breakdown(rs, "difficulty"), "by_question_type": _breakdown(rs, "question_type"),
            "consistency": _consistency(rs), "deployment": _deployment(session, em, rs),
            "needs_human_review": sum(1 for r in rs if r["needs_human_review"]),
            "review_status": dict(sorted((k, sum(1 for r in rs if r["review_status"] == k))
                                         for k in {r["review_status"] for r in rs})),
            "real_inference_responses": sum(1 for r in rs if r["real_inference"]),
        })
    return {
        "experiment": {"id": exp.id, "name": exp.name, "status": exp.status, "mode": exp.mode, "split": exp.split,
                       "repeats": exp.repeats, "created_at": exp.created_at.isoformat(),
                       "finished_at": exp.finished_at.isoformat() if exp.finished_at else None, "config": exp.config,
                       "benchmarks": bnames},
        "models": per_model,
        "n_rows": len(rows),
    }


def comparability_key(exp: Experiment) -> tuple:
    c = exp.config
    return (tuple(sorted(exp.benchmark_version_ids)), exp.split, exp.mode,
            (c.get("prompt_template") or {}).get("id"), (c.get("judge") or {}).get("id"),
            (c.get("scoring_profile") or {}).get("id"), c.get("generation", {}).get("max_tokens"),
            c.get("generation", {}).get("temperature"))


LEADERBOARDS = {
    "overall": ("Best overall educational model", "academic score % (all subjects)"),
    "mathematics": ("Best Mathematics model", "score % on Mathematics questions"),
    "science": ("Best Science model", "score % on Biology/Chemistry/Physics/Combined Science/Agriculture"),
    "explanation": ("Best explanation model", "mean judge 'explanation' dimension"),
    "small": ("Best small model (≤ 2B parameters)", "academic score % among models with ≤ 2B parameters"),
    "low_memory": ("Best low-memory model", "academic score % among models with peak RSS ≤ 3 GB"),
    "fastest": ("Fastest model", "mean generation tokens/s"),
    "offline": ("Best offline deployment candidate", "academic score % among models with peak RSS ≤ 3 GB, ≥ 5 tok/s and failure rate ≤ 5%"),
}


def leaderboards(session: Session, board: str = "overall", min_scored: int = 1,
                 workspace_id: str | None = None) -> dict[str, Any]:
    exps = list(session.scalars(select(Experiment).where(Experiment.status.in_(["completed", "completed_with_failures"]))))
    if workspace_id:
        from ..platform import workspaces

        default_id = workspaces.default_workspace(session).id
        exps = [e for e in exps if (e.workspace_id or default_id) == workspace_id]
    groups: dict[tuple, list] = defaultdict(list)
    for exp in exps:
        summ = experiment_summary(session, exp)
        rows = collect(session, exp)
        for m in summ["models"]:
            if m["is_dry_run"]:
                continue
            rs = [r for r in rows if r["experiment_model_id"] == m["experiment_model_id"]]
            if board == "mathematics":
                sub = [r for r in rs if r["subject"] in MATHS]
            elif board == "science":
                sub = [r for r in rs if r["subject"] in SCIENCE]
            else:
                sub = rs
            acad = _academic(sub, None)
            dep = m["deployment"]
            value: float | None
            if board == "explanation":
                value = acad["dimensions"]["explanation"]["mean"]
                value = round(100 * value, 2) if value is not None else None
            elif board == "fastest":
                value = dep["mean_tokens_per_s"]
            else:
                value = acad["score_pct"]
            eligible, reason = True, ""
            if board == "small" and not (m["parameter_count"] and m["parameter_count"] <= 2_000_000_000):
                eligible, reason = False, "parameter count unknown or > 2B"
            if board in ("low_memory", "offline") and not (dep["peak_rss_mb"] and dep["peak_rss_mb"] <= 3072):
                eligible, reason = False, "peak RSS unknown or > 3 GB"
            if board == "offline" and not ((dep["mean_tokens_per_s"] or 0) >= 5 and (acad["failure_rate_pct"] or 0) <= 5):
                eligible, reason = False, "speed < 5 tok/s or failure rate > 5%"
            if acad["n_scored"] < min_scored and board != "fastest":
                eligible, reason = False, "no scored responses in this category"
            groups[comparability_key(exp)].append({
                "experiment_id": exp.id, "experiment_name": exp.name, "date": (exp.finished_at or exp.created_at).isoformat(),
                "model_name": m["model_name"], "model_id": m["model_id"], "quantization": m["quantization"],
                "value": value, "sample_size": acad["n_scored"], "coverage_pct": acad["coverage_pct"],
                "benchmarks": list(summ["experiment"]["benchmarks"].values()), "split": exp.split, "mode": exp.mode,
                "eligible": eligible and value is not None, "ineligible_reason": reason or (None if value is not None else "metric unavailable"),
            })
    out_groups = []
    for key, entries in groups.items():
        ranked = sorted([e for e in entries if e["eligible"]], key=lambda e: e["value"], reverse=True)
        for i, e in enumerate(ranked, 1):
            e["rank"] = i
        out_groups.append({
            "comparability": {"benchmark_versions": list(key[0]), "split": key[1], "mode": key[2], "prompt_template_id": key[3],
                              "judge_provider_id": key[4], "scoring_profile_id": key[5]},
            "benchmarks": entries[0]["benchmarks"] if entries else [],
            "ranked": ranked, "unranked": [e for e in entries if not e["eligible"]],
        })
    title, metric = LEADERBOARDS[board]
    return {"board": board, "title": title, "metric": metric, "groups": out_groups,
            "note": "Models are ranked only against entries from comparable test conditions (same benchmark versions, split, mode, prompt, judge and scoring profile)."}
