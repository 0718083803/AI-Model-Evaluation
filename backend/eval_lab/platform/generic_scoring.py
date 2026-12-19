"""Aggregation for universal dataset experiments.

Scored and unscored responses are reported separately. Timeouts/runtime failures and missing
references are never folded into a zero score; coverage is always shown next to percentages.
"""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..orm import (
    Dataset, DatasetRecord, DatasetVersion, Experiment, GenericEvaluation, GenericResponse, Workspace,
)

UNSCORED_OUTCOMES = {"skipped", "pending_review", "evaluation_failure", "unanswered", "timeout", "runtime_failure"}


def _effective(evs: list[GenericEvaluation]) -> GenericEvaluation | None:
    human = [e for e in evs if e.role == "human" and e.is_current]
    if human:
        return max(human, key=lambda e: e.created_at)
    prim = [e for e in evs if e.role == "primary" and e.is_current]
    return max(prim, key=lambda e: e.created_at) if prim else None


def _median(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 2) if xs else None


def _pct(a: float, b: float) -> float | None:
    return round(100 * a / b, 2) if b else None


def collect(session: Session, exp: Experiment, reveal: bool = False) -> list[dict[str, Any]]:
    if not exp.dataset_version_id:
        return []
    ems = {em.id: em for em in exp.models}
    resps = list(session.scalars(select(GenericResponse).where(GenericResponse.experiment_id == exp.id)))
    record_ids = {r.dataset_record_id for r in resps}
    records = {r.id: r for r in session.scalars(select(DatasetRecord).where(DatasetRecord.id.in_(record_ids)))} if record_ids else {}
    evs_by: dict[str, list[GenericEvaluation]] = defaultdict(list)
    if resps:
        for ev in session.scalars(select(GenericEvaluation).where(GenericEvaluation.response_id.in_([r.id for r in resps]))):
            evs_by[ev.response_id].append(ev)
    blind = bool(exp.config.get("blind")) and not reveal
    rows = []
    for r in resps:
        em = ems.get(r.experiment_model_id)
        rec = records.get(r.dataset_record_id)
        if em is None or rec is None:
            continue
        ev = _effective(evs_by.get(r.id, []))
        meta = rec.metadata_json or {}
        rows.append({
            "response_id": r.id, "experiment_model_id": em.id, "model_id": em.model_id,
            "model_name": em.blind_label if blind else em.model_snapshot.get("name"),
            "identity_hidden": blind, "blind_label": em.blind_label,
            "record_id": rec.id, "external_id": rec.external_id,
            "dataset_version_id": exp.dataset_version_id, "split": rec.split, "repeat": r.repeat_index,
            "input": rec.input, "reference": rec.reference, "metadata": meta,
            "category": str(meta.get("category") or meta.get("subject") or "unspecified"),
            "difficulty": str(meta.get("difficulty") or "unrated"),
            "prompt": r.prompt, "response_text": r.response_text, "response_status": r.status, "error": r.error,
            "outcome": ev.outcome if ev else "evaluation_failure", "score": ev.score if ev else None,
            "max_score": (ev.max_score if ev and ev.max_score is not None else (exp.evaluation_config or {}).get("max_score")),
            "method": ev.method if ev else None, "evaluator": ev.evaluator if ev else None,
            "explanation": ev.explanation if ev else None, "needs_human_review": ev.needs_human_review if ev else True,
            "evaluation_raw": ev.raw if ev else None, "evaluation_id": ev.id if ev else None,
            "ttft_ms": r.ttft_ms, "latency_ms": r.latency_ms,
            "input_tokens": r.input_tokens, "tokens": r.completion_tokens,
            "tokens_per_s": r.tokens_per_s, "peak_rss_mb": r.peak_rss_mb,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "inference_provider": r.inference_provider, "n_ctx": r.n_ctx,
            "generation_settings": r.generation_settings or {}, "real_inference": bool(r.real_inference),
            "review_status": r.review_status or "pending", "review_comment": r.review_comment,
            "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
        })
    return rows


def _academic(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [r for r in rows if r["outcome"] not in UNSCORED_OUTCOMES and r["score"] is not None and r["max_score"]]
    got = sum(float(r["score"]) for r in scored)
    mx = sum(float(r["max_score"]) for r in scored)
    outcomes = Counter(r["outcome"] for r in rows)
    statuses = Counter(r["response_status"] for r in rows)
    return {
        "n_responses": len(rows), "n_scored": len(scored), "coverage_pct": _pct(len(scored), len(rows)),
        "marks_awarded": round(got, 4), "marks_available": round(mx, 4), "score_pct": _pct(got, mx),
        "outcomes": dict(outcomes), "response_statuses": dict(statuses),
        "unscored": sum(1 for r in rows if r["outcome"] in UNSCORED_OUTCOMES or r["score"] is None),
        "runtime_failures": statuses.get("runtime_failure", 0), "timeouts": statuses.get("timeout", 0),
        "empty": statuses.get("empty", 0),
        "evaluation_failures": outcomes.get("evaluation_failure", 0), "skipped": outcomes.get("skipped", 0),
        "pending_review": outcomes.get("pending_review", 0),
        "needs_human_review": sum(1 for r in rows if r["needs_human_review"]),
        "real_inference_responses": sum(1 for r in rows if r["real_inference"]),
    }


def classification_metrics(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    pairs = []
    for r in rows:
        raw = r.get("evaluation_raw") or {}
        if r["method"] == "classification" and raw.get("predicted") is not None and raw.get("expected") is not None:
            pairs.append((str(raw["expected"]), str(raw["predicted"])))
    if not pairs:
        return None
    labels = sorted({a for a, _ in pairs} | {b for _, b in pairs})
    confusion = {a: {b: 0 for b in labels} for a in labels}
    for expected, predicted in pairs:
        if predicted not in confusion[expected]:
            confusion[expected][predicted] = 0
        confusion[expected][predicted] += 1
    per_label = {}
    for label in labels:
        tp = confusion.get(label, {}).get(label, 0)
        fp = sum(confusion.get(other, {}).get(label, 0) for other in labels if other != label)
        fn = sum(confusion.get(label, {}).get(other, 0) for other in labels if other != label)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_label[label] = {"precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3),
                            "support": sum(confusion.get(label, {}).values())}
    support = {lab: v["support"] for lab, v in per_label.items()}
    total = sum(support.values()) or 1
    return {
        "n": len(pairs), "labels": labels, "confusion_matrix": confusion,
        "accuracy": round(sum(confusion[l][l] for l in labels) / len(pairs), 3),
        "per_label": per_label,
        "macro_f1": round(sum(v["f1"] for v in per_label.values()) / len(labels), 3),
        "weighted_f1": round(sum(per_label[l]["f1"] * support[l] for l in labels) / total, 3),
    }


def _by(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[str(r.get(key) or "unspecified")].append(r)
    out = {}
    for k, rs in sorted(groups.items()):
        a = _academic(rs)
        out[k] = {"n": len(rs), "n_scored": a["n_scored"], "score_pct": a["score_pct"], "coverage_pct": a["coverage_pct"]}
    return out


def model_metrics(session: Session, exp: Experiment, em: Any, rows: list[dict[str, Any]],
                  reveal: bool = False) -> dict[str, Any]:
    rs = [r for r in rows if r["experiment_model_id"] == em.id]
    ok = [r for r in rs if r["response_status"] in ("ok", "empty")]
    tps = [r["tokens_per_s"] for r in ok if r["tokens_per_s"]]
    inp = [r["input_tokens"] for r in rs if r.get("input_tokens") is not None]
    rss = [r["peak_rss_mb"] for r in rs if r["peak_rss_mb"]]
    reviews = Counter(r["review_status"] for r in rs)
    hidden = bool(exp.config.get("blind")) and not reveal
    remote = (em.runtime_info or {}).get("remote_cloud") or {}
    hardware = remote.get("hardware") or {}
    deployment = {
        "load_time_ms": em.load_time_ms, "load_status": em.status, "load_error": em.error,
        "median_ttft_ms": _median([r["ttft_ms"] for r in ok]),
        "median_latency_ms": _median([r["latency_ms"] for r in ok]),
        "mean_tokens_per_s": round(statistics.mean(tps), 2) if tps else None,
        "mean_input_tokens": round(statistics.mean(inp), 1) if inp else None,
        "total_input_tokens": sum(inp) if inp else None,
        "peak_rss_mb": round(max(rss), 1) if rss else None,
        "timeouts": sum(1 for r in rs if r["response_status"] == "timeout"),
        "runtime_failures": sum(1 for r in rs if r["response_status"] == "runtime_failure"),
        "unavailable_metrics": (["CPU utilisation is not sampled"] if exp.mode == "remote_cloud"
                                else ["CPU utilisation is not sampled",
                                      "GPU/VRAM metrics are not captured by this runtime"]),
    }
    if exp.mode == "remote_cloud":
        deployment["cloud"] = {
            "provider": remote.get("provider"), "runtime": remote.get("runtime"),
            "hardware": hardware, "repo_id": remote.get("repo_id"),
            "revision": remote.get("revision"), "imported_at": (em.runtime_info or {}).get("imported_at"),
        }
    return {
        "experiment_model_id": em.id, "model_id": em.model_id,
        "model_name": em.blind_label if hidden else em.model_snapshot.get("name"),
        "blind_label": em.blind_label, "identity_hidden": hidden,
        "runtime": em.model_snapshot.get("runtime"), "quantization": em.model_snapshot.get("quantization"),
        "parameter_count": em.model_snapshot.get("parameter_count"), "is_dry_run": em.model_snapshot.get("is_dry_run", False),
        "academic": _academic(rs), "classification": classification_metrics(rs),
        "by_category": _by(rs, "category"), "by_difficulty": _by(rs, "difficulty"), "by_split": _by(rs, "split"),
        "deployment": deployment,
        "reviews": dict(reviews), "real_inference_responses": sum(1 for r in rs if r["real_inference"]),
    }


def summary(session: Session, exp: Experiment, reveal: bool = False) -> dict[str, Any]:
    rows = collect(session, exp, reveal)
    ds = session.get(Dataset, session.get(DatasetVersion, exp.dataset_version_id).dataset_id) if exp.dataset_version_id else None
    v = session.get(DatasetVersion, exp.dataset_version_id) if exp.dataset_version_id else None
    models = [model_metrics(session, exp, em, rows, reveal) for em in exp.models]
    ranked = sorted([m for m in models if m["academic"]["score_pct"] is not None],
                    key=lambda m: m["academic"]["score_pct"], reverse=True)
    for i, m in enumerate(ranked, 1):
        m["rank"] = i
    selected_records = (exp.config.get("dataset") or {}).get("selected_records")
    counts = {
        "dataset_records": v.record_count if v else None,
        "selected_records": selected_records,
        "question_rows": len({r["record_id"] for r in rows}),
        "response_rows": len(rows),
        "scored_response_rows": sum(1 for r in rows if r["outcome"] not in UNSCORED_OUTCOMES and r["score"] is not None and r["max_score"]),
        "failed_response_rows": sum(1 for r in rows if r["response_status"] in ("timeout", "runtime_failure")),
        "unscored_response_rows": sum(1 for r in rows if r["outcome"] in UNSCORED_OUTCOMES or r["score"] is None),
        "reviewed_response_rows": sum(1 for r in rows if r["review_status"] != "pending"),
    }
    return {
        "experiment": {
            "id": exp.id, "name": exp.name, "status": exp.status, "kind": "dataset", "mode": exp.mode,
            "workspace_id": exp.workspace_id, "task_type": exp.task_type, "split": exp.split, "repeats": exp.repeats,
            "created_at": exp.created_at.isoformat(), "started_at": exp.started_at.isoformat() if exp.started_at else None,
            "finished_at": exp.finished_at.isoformat() if exp.finished_at else None, "job_id": exp.job_id,
            "config": exp.config, "blind": bool(exp.config.get("blind")),
        },
        "dataset": {
            "id": ds.id if ds else None, "name": ds.name if ds else None, "task_type": exp.task_type,
            "version_id": v.id if v else None, "version": v.version if v else None,
            "record_count": v.record_count if v else None, "split_counts": (v.stats or {}).get("splits") if v else None,
            "schema": exp.config.get("dataset", {}).get("schema"), "source": exp.config.get("dataset", {}).get("source"),
        },
        "models": models, "ranked": ranked,
        "n_rows": counts["response_rows"],
        "n_response_rows": counts["response_rows"],
        "n_question_rows": counts["question_rows"],
        "n_scored_response_rows": counts["scored_response_rows"],
        "n_failed_response_rows": counts["failed_response_rows"],
        "n_unscored_response_rows": counts["unscored_response_rows"],
        "n_reviewed_response_rows": counts["reviewed_response_rows"],
        "counts": counts,
        "notes": [
            "n_rows is the number of response rows; n_question_rows counts distinct dataset records with at least one response.",
            "Percentages use only responses with a numeric score; coverage is shown separately.",
            "Timeouts, runtime failures, skipped items and pending reviews are not converted to zero.",
            "Classification precision/recall/F1 are descriptive for this sample, not a population estimate.",
        ] + (["Model identities are hidden (blind mode). Reveal only if necessary; the reveal is audited."] if exp.config.get("blind") and not reveal else []),
    }


def comparison(session: Session, exp: Experiment, reveal: bool = False) -> dict[str, Any]:
    rows = collect(session, exp, reveal)
    hidden = bool(exp.config.get("blind")) and not reveal
    models = {em.id: (em.blind_label if hidden else em.model_snapshot.get("name")) for em in exp.models}
    table: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = r["record_id"]
        t = table.setdefault(key, {
            "record_id": key, "external_id": r["external_id"], "split": r["split"], "category": r["category"],
            "difficulty": r["difficulty"], "input": r["input"], "reference": r["reference"], "cells": {},
        })
        t["cells"].setdefault(models[r["experiment_model_id"]], {})[f"repeat{r['repeat']}"] = {
            "response_id": r["response_id"], "score": r["score"], "max_score": r["max_score"],
            "outcome": r["outcome"], "response_text": r["response_text"], "latency_ms": r["latency_ms"],
            "tokens_per_s": r["tokens_per_s"], "method": r["method"], "review_status": r["review_status"],
        }
    wins = {name: 0 for name in models.values()}
    ties = 0
    for t in table.values():
        best = None
        for name, cell in t["cells"].items():
            vals = [c["score"] / c["max_score"] for c in cell.values() if c["score"] is not None and c["max_score"]]
            val = statistics.mean(vals) if vals else None
            if val is None:
                continue
            if best is None or val > best[0]:
                best = (val, [name])
            elif val == best[0]:
                best[1].append(name)
        if best:
            if len(best[1]) == 1:
                wins[best[1][0]] += 1
            else:
                ties += 1
    return {
        "experiment": {"id": exp.id, "name": exp.name, "blind": bool(exp.config.get("blind"))},
        "columns": list(models.values()), "rows": list(table.values()), "wins": wins, "ties": ties,
        "note": "Cell wins are descriptive counts on this dataset/version; ties and unscored cells are not wins.",
    }


def workspace_analytics(session: Session, ws: Workspace) -> dict[str, Any]:
    exps = list(session.scalars(select(Experiment).where(Experiment.workspace_id == ws.id)))
    datasets = list(session.scalars(select(Dataset).where(Dataset.workspace_id == ws.id)))
    by_status = Counter(e.status for e in exps)
    by_task = Counter(d.task_type for d in datasets)
    completed = [e for e in exps if e.status in ("completed", "completed_with_failures")]
    rows_count = 0
    if completed:
        rows_count = int(session.scalar(select(func.count(GenericResponse.id)).where(
            GenericResponse.experiment_id.in_([e.id for e in completed]))) or 0)
    record_total = int(session.scalar(select(func.count(DatasetRecord.id)).join(
        DatasetVersion, DatasetRecord.version_id == DatasetVersion.id).join(
        Dataset, DatasetVersion.dataset_id == Dataset.id).where(Dataset.workspace_id == ws.id)) or 0)
    return {
        "workspace": {"id": ws.id, "name": ws.name, "kind": ws.kind},
        "datasets": {"total": len(datasets), "by_task": dict(by_task), "records": record_total},
        "experiments": {"total": len(exps), "by_status": dict(by_status), "completed": len(completed),
                        "responses": rows_count},
        "recent": sorted([{"id": e.id, "name": e.name, "status": e.status, "task_type": e.task_type,
                           "created_at": e.created_at.isoformat()} for e in exps],
                         key=lambda x: x["created_at"], reverse=True)[:8],
    }
