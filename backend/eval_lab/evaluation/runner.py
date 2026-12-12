"""Experiment creation, execution (resumable), evaluation, human marking and judge calibration."""
from __future__ import annotations

import logging
import statistics
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import __version__
from ..config import GenerationDefaults, get_settings
from ..db import session_scope, utcnow
from ..jobs import JobCancelled, JobContext, handler
from ..orm import (
    BenchmarkQuestion, BenchmarkSuite, BenchmarkVersion, CriterionScore, Document, EvaluationResult, Experiment,
    ExperimentModel, HardwareMeasurement, LLMModel, ModelResponse, PromptTemplate, ProviderConfig, ScoringProfile, audit,
)
from ..providers.base import ProviderError, ProviderTimeout
from ..providers.llamacpp import loaded_models
from ..providers.registry import (ExternalTransmissionBlocked, build_provider, describe_external, ensure_external_allowed,
                                  external_processing_snapshot)
from . import graders, smoke_marker, smoke_specs
from .judge import JUDGE_PROMPT_VERSION, judge
from .retrieval import Retriever
from .templates import render

log = logging.getLogger(__name__)

BENCHMARK_EXTERNAL_DATA = "the benchmark questions, retrieved passages, role instructions and generated answers"


class ExperimentError(Exception):
    pass


def _provider_snapshot(cfg: ProviderConfig | None) -> dict[str, Any] | None:
    if not cfg:
        return None
    return {"id": cfg.id, "name": cfg.name, "kind": cfg.kind, "model_name": cfg.model_name, "base_url": cfg.base_url,
            "is_external": cfg.is_external, "temperature": cfg.temperature, "max_tokens": cfg.max_tokens}


def create_experiment(session: Session, data: dict[str, Any]) -> Experiment:
    models = [session.get(LLMModel, mid) for mid in data["model_ids"]]
    if not models or any(m is None for m in models):
        raise ExperimentError("Select at least one valid model")
    from ..modellab.service import model_file

    for m in models:
        assert m is not None
        if m.runtime == "mock":
            continue
        if m.verification_status in ("unsupported_format", "retired"):
            raise ExperimentError(f"Model '{m.name}' is not usable (status {m.verification_status})")
        if m.runtime == "ollama":
            continue
        if m.runtime == "openai_compat" and m.provider_config_id:
            cfg = session.get(ProviderConfig, m.provider_config_id)
            if cfg is None or not cfg.base_url:
                raise ExperimentError(f"Model '{m.name}' has no usable provider configuration")
            continue
        mf = model_file(m)
        if mf is None or mf.status != "present":
            raise ExperimentError(f"Model '{m.name}' is not installed (model file missing)")
        if not mf.path or not Path(mf.path).is_file():
            raise ExperimentError(f"Model '{m.name}' file is missing from disk")
    versions = [session.get(BenchmarkVersion, vid) for vid in data["benchmark_version_ids"]]
    if not versions or any(v is None for v in versions):
        raise ExperimentError("Select at least one benchmark version")
    from ..platform import workspaces

    ws = workspaces.resolve(session, data.get("workspace_id"))
    default_ws_id = workspaces.default_workspace(session).id
    for v in versions:
        assert v is not None
        if v.status != "published":
            raise ExperimentError("Only published (frozen) benchmark versions can be evaluated")
        suite = session.get(BenchmarkSuite, v.suite_id)
        if suite is not None and (suite.workspace_id or default_ws_id) != ws.id:
            raise ExperimentError("Benchmark version belongs to a different workspace")
    split = data.get("split", "test")
    if split not in ("dev", "validation", "test", "all"):
        raise ExperimentError("Invalid split")
    tpl = session.get(PromptTemplate, data["prompt_template_id"]) if data.get("prompt_template_id") else None
    if not tpl:
        raise ExperimentError("Select a prompt template")
    sp = session.get(ScoringProfile, data["scoring_profile_id"]) if data.get("scoring_profile_id") else \
        session.scalar(select(ScoringProfile).order_by(ScoringProfile.created_at))
    s = get_settings()
    judge_id = data.get("judge_provider_id", s.judge_provider_id) or None
    judge2_id = data.get("second_judge_provider_id", s.second_judge_provider_id) or None
    jcfg = session.get(ProviderConfig, judge_id) if judge_id else None
    j2cfg = session.get(ProviderConfig, judge2_id) if judge2_id else None
    external = external_processing_snapshot(
        session, [m for m in models if m is not None],
        [("judge", jcfg), ("second_judge", j2cfg)], BENCHMARK_EXTERNAL_DATA)
    if external is not None and s.external_ai_enabled and not data.get("external_consent"):
        raise ExperimentError(
            f"This experiment would send {external['data']} to {describe_external(external)}. "
            "Confirm per-run consent (external_consent=true) or choose local providers. External AI is enabled in Settings.")
    params = GenerationDefaults.model_validate({**s.generation_defaults.model_dump(), **(data.get("generation") or {})})
    repeats = max(1, min(int(data.get("repeats", 1)), 20))
    bweights = data.get("benchmark_weights") or {v.id: 1.0 for v in versions if v}  # type: ignore[union-attr]
    exp = Experiment(
        name=data["name"], description=data.get("description"), mode=tpl.mode, split=split, repeats=repeats,
        workspace_id=ws.id,
        benchmark_version_ids=[v.id for v in versions if v], benchmark_weights=bweights, prompt_template_id=tpl.id,
        scoring_profile_id=sp.id if sp else None, judge_provider_id=judge_id, second_judge_provider_id=judge2_id,
        status="draft",
    )
    exp.config = {
        "app_version": __version__,
        "generation": params.model_dump(),
        "vary_seed_per_repeat": bool(data.get("vary_seed_per_repeat", False)),
        "prompt_template": {"id": tpl.id, "name": tpl.name, "version": tpl.version, "mode": tpl.mode,
                            "system_prompt": tpl.system_prompt, "user_template": tpl.user_template},
        "scoring_profile": {"id": sp.id, "name": sp.name, "version": sp.version, "weights": sp.weights} if sp else None,
        "judge": _provider_snapshot(jcfg), "second_judge": _provider_snapshot(j2cfg),
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
        "judge_disagreement_threshold": s.judge_disagreement_threshold,
        "benchmarks": [{"id": v.id, "suite_id": v.suite_id, "version": v.version, "purpose": v.purpose} for v in versions if v],
        "timeout_s": float(data.get("timeout_s") or s.default_request_timeout_s),
        "retrieval_k": int(data.get("retrieval_k", 3)),
        "measure_hardware": bool(data.get("measure_hardware", True)),
        "output_formats": data.get("output_formats") or ["json", "csv", "html"],
        "external_consent": bool(data.get("external_consent", False)),
        "external_processing": external,
    }
    for i, m in enumerate(models, 1):
        assert m is not None
        exp.models.append(ExperimentModel(
            model_id=m.id, blind_label=f"Candidate-{i}", params=params.model_dump(),
            model_snapshot={"id": m.id, "name": m.name, "version": m.version, "runtime": m.runtime,
                            "quantization": m.quantization, "architecture": m.architecture,
                            "parameter_count": m.parameter_count, "file_format": m.file_format, "remote_model_name": m.remote_model_name,
                            "size_bytes": sum((f.size_bytes or 0) for f in m.files), "sha256": [f.sha256 for f in m.files],
                            "is_dry_run": m.runtime == "mock"},
        ))
    session.add(exp)
    session.flush()
    audit(session, "experiment.create", "experiment", exp.id, name=exp.name)
    return exp


def experiment_items(session: Session, exp: Experiment) -> list[BenchmarkQuestion]:
    items = []
    for vid in exp.benchmark_version_ids:
        q = select(BenchmarkQuestion).where(BenchmarkQuestion.version_id == vid)
        if exp.split != "all":
            q = q.where(BenchmarkQuestion.split == exp.split)
        items.extend(session.scalars(q.order_by(BenchmarkQuestion.id)))
    return items


def _doc_external(session: Session, doc_id: str | None) -> bool | None:
    d = session.get(Document, doc_id) if doc_id else None
    return d.provenance.external_processing_permitted if d and d.provenance else None


def outcome_for(score: float | None, max_score: float | None) -> str:
    if score is None or not max_score:
        return "pending_review"
    if score >= max_score - 1e-9:
        return "correct"
    if score <= 1e-9:
        return "incorrect"
    return "partially_correct"


def evaluate_response(session: Session, resp: ModelResponse, exp: Experiment, judge_cache: dict[str, Any]) -> EvaluationResult:
    """Create the primary evaluation (and optional second-judge evaluation) for one response."""
    bq = session.get(BenchmarkQuestion, resp.benchmark_question_id)
    assert bq is not None and bq.snapshot is not None
    snap = bq.snapshot
    marks = float(snap.get("marks") or 0)
    ans = snap.get("answer") or {}
    for old in session.scalars(select(EvaluationResult).where(EvaluationResult.response_id == resp.id, EvaluationResult.role == "primary")):
        old.is_current = False

    def mk(**kw: Any) -> EvaluationResult:
        ev = EvaluationResult(response_id=resp.id, role=kw.pop("role", "primary"), **kw)
        session.add(ev)
        return ev

    if resp.status in ("timeout", "runtime_failure"):
        return mk(method="none", outcome=resp.status, score=0.0, max_score=marks, explanation=resp.error)
    if resp.status == "empty" or not (resp.response_text or "").strip():
        return mk(method="none", outcome="unanswered", score=0.0, max_score=marks, explanation="Empty response",
                  dimension_scores={"correctness": 0.0})
    if not snap.get("auto_scorable", True):
        return mk(method="none", outcome="pending_review", max_score=marks, needs_human_review=True,
                  explanation="Question is marked unsuitable for automatic scoring (e.g. depends on a figure); human marking required.")
    # deterministic paths
    if snap.get("question_type") == "multiple_choice" and ans.get("correct_option"):
        g = graders.grade_mcq(resp.response_text or "", ans["correct_option"], snap.get("options"), marks)
        return mk(method=g.method, outcome=g.outcome, score=g.score, max_score=marks, explanation=g.explanation, raw=g.parsed,
                  dimension_scores={"correctness": g.score / marks if marks else 0.0}, confidence=1.0)
    if ans.get("numeric_answer") is not None:
        g = graders.grade_numeric(resp.response_text or "", float(ans["numeric_answer"]), marks, ans.get("numeric_tolerance"),
                                  ans.get("numeric_rel_tolerance"), ans.get("unit"))
        return mk(method=g.method, outcome=g.outcome, score=g.score, max_score=marks, explanation=g.explanation, raw=g.parsed,
                  dimension_scores={"correctness": g.score / marks if marks else 0.0}, confidence=0.9 if not g.parsed.get("less_reliable") else 0.6,
                  needs_human_review=bool(g.parsed.get("less_reliable")) and g.outcome == "incorrect")
    # controlled smoke test: explicit four-dimension deterministic specification on the frozen version
    version = session.get(BenchmarkVersion, bq.version_id)
    rules = (version.marking_rules or {}) if version else {}
    spec = ((rules.get("questions") or {}).get(snap.get("question_id"))) if rules.get("marker") == smoke_specs.MARKER else None
    if spec:
        g = smoke_marker.grade(resp.response_text or "", spec, marks or 20.0)
        return mk(method=smoke_specs.MARKER, outcome=g.outcome, score=g.score, max_score=g.max_score,
                  explanation=g.explanation, raw=g.raw,
                  dimension_scores={"correctness": g.factual / 5.0, "reasoning": g.reasoning / 5.0,
                                    "explanation": g.completeness / 5.0, "clarity": g.instruction / 5.0},
                  confidence=g.confidence, needs_human_review=g.needs_human_review)
    # subjective -> judge
    if not ans.get("text") or not (snap.get("rubric") or {}).get("criteria"):
        return mk(method="none", outcome="pending_review", max_score=marks, needs_human_review=True,
                  explanation="No approved reference answer/rubric: unsuitable for automatic scoring until reviewed.")
    jcfg_snap = exp.config.get("judge")
    if not jcfg_snap:
        return mk(method="none", outcome="pending_review", max_score=marks, needs_human_review=True,
                  explanation="No evaluation judge configured; subjective answer awaits human marking.")
    primary = _run_judge(session, resp, snap, exp, jcfg_snap["id"], "primary", judge_cache)
    j2 = exp.config.get("second_judge")
    if j2 and primary.method == "judge" and primary.score is not None:
        second = _run_judge(session, resp, snap, exp, j2["id"], "second_judge", judge_cache)
        if second.score is not None and marks:
            diff = abs(second.score - primary.score) / marks
            if diff > float(exp.config.get("judge_disagreement_threshold", 0.25)):
                primary.needs_human_review = True
                primary.raw = {**primary.raw, "judge_disagreement": round(diff, 3), "second_judge_score": second.score}
    return primary


def _run_judge(session: Session, resp: ModelResponse, snap: dict[str, Any], exp: Experiment, provider_id: str, role: str,
               cache: dict[str, Any]) -> EvaluationResult:
    marks = float(snap.get("marks") or 0)
    cfg = session.get(ProviderConfig, provider_id)
    if cfg is None:
        ev = EvaluationResult(response_id=resp.id, role=role, method="judge", outcome="evaluation_failure", max_score=marks,
                              explanation="Judge provider configuration was deleted")
        session.add(ev)
        return ev
    try:
        ensure_external_allowed(cfg, [_doc_external(session, snap.get("source_document_id"))])
    except ExternalTransmissionBlocked as e:
        ev = EvaluationResult(response_id=resp.id, role=role, method="judge", outcome="pending_review", max_score=marks,
                              needs_human_review=True, explanation=f"Not sent to external judge: {e}", judge_provider_id=cfg.id)
        session.add(ev)
        return ev
    if cfg.id not in cache:
        cache[cfg.id] = build_provider(cfg)
    v = judge(cache[cfg.id], snap, resp.response_text or "", cfg.temperature, cfg.max_tokens, cfg.timeout_s, attempts=1 + cfg.max_retries)
    jm = f"{cfg.kind}:{cfg.model_name or cfg.name}"
    if not v.ok:
        ev = EvaluationResult(response_id=resp.id, role=role, method="judge", outcome="evaluation_failure", max_score=marks,
                              explanation=v.error, judge_provider_id=cfg.id, judge_model=jm, needs_human_review=True)
        session.add(ev)
        return ev
    ev = EvaluationResult(
        response_id=resp.id, role=role, method="judge", outcome=outcome_for(v.score, v.max_score), score=v.score, max_score=marks,
        dimension_scores=v.dimension_scores, judge_provider_id=cfg.id, judge_model=jm, explanation=v.explanation,
        factual_errors=v.factual_errors, missing_points=v.missing_points, uncertain=v.uncertain, confidence=v.confidence,
        needs_human_review=v.needs_human_review, raw={**v.raw, "consistency_issues": v.consistency_issues},
    )
    for c in v.criteria:
        crit_desc = next((x["description"] for x in (snap.get("rubric") or {}).get("criteria", []) if x["id"] == c["criterion_id"]), None)
        ev.criteria.append(CriterionScore(criterion_id=c["criterion_id"], description=crit_desc, awarded=c["awarded"],
                                          max_marks=c["max_marks"], comment=c["comment"]))
    session.add(ev)
    return ev


def _set_status(exp_id: str, status: str) -> None:
    with session_scope() as s:
        exp = s.get(Experiment, exp_id)
        if exp:
            exp.status = status
            exp.finished_at = utcnow()


@handler("experiments.run")
def _job_run_experiment(ctx: JobContext) -> dict[str, Any]:
    exp_id = ctx.params["experiment_id"]
    with session_scope() as s:
        exp = s.get(Experiment, exp_id)
        if not exp:
            raise ExperimentError("Experiment not found")
        require_external_consent(s, exp)
        exp.status = "running"
        exp.started_at = exp.started_at or utcnow()
        em_ids = [em.id for em in exp.models]
        item_ids = [i.id for i in experiment_items(s, exp)]
        repeats = exp.repeats
        cfg = dict(exp.config)
    params = GenerationDefaults.model_validate(cfg["generation"])
    total = len(em_ids) * len(item_ids) * repeats
    done = 0
    judge_cache: dict[str, Any] = {}
    retriever: dict[str, Retriever] = {}
    failures = 0
    try:
        for em_id in em_ids:
            with session_scope() as s:
                em = s.get(ExperimentModel, em_id)
                assert em is not None
                m = s.get(LLMModel, em.model_id)
                runtime_name = m.runtime if m else "missing"
                existing = {(r.benchmark_question_id, r.repeat_index) for r in s.scalars(
                    select(ModelResponse).where(ModelResponse.experiment_model_id == em_id))}
                if len(existing) >= len(item_ids) * repeats:
                    done += len(existing)
                    em.status = "completed"
                    continue
                em.status = "running"
                label = em.blind_label
                try:
                    from ..modellab.service import provider_for_model

                    provider, load_ms = provider_for_model(s, m, params)  # type: ignore[arg-type]
                    if load_ms is not None:
                        em.load_time_ms = load_ms
                        s.add(HardwareMeasurement(experiment_model_id=em_id, metric="load_time", value=load_ms, unit="ms"))
                    if m.runtime == "llamacpp_server":  # type: ignore[union-attr]
                        srv = loaded_models.current["server"] if loaded_models.current else None
                        if srv and srv.idle_rss_mb:
                            s.add(HardwareMeasurement(experiment_model_id=em_id, metric="idle_rss", value=srv.idle_rss_mb, unit="MB"))
                        em.runtime_info = {"runtime": "llama.cpp llama-server", "binary": get_settings().llama_server_path,
                                           "args": srv.args() if srv else None}
                    else:
                        em.runtime_info = {"runtime": m.runtime}  # type: ignore[union-attr]
                        s.add(HardwareMeasurement(experiment_model_id=em_id, metric="peak_rss", value=None, unit="MB", available=False,
                                                  note=f"Process memory is not measurable for runtime {m.runtime}"))  # type: ignore[union-attr]
                except ProviderError as e:
                    em.status, em.error = "load_failed", str(e)
                    load_error = str(e)
                    provider = None
                else:
                    load_error = None
            for item_id in item_ids:
                for r in range(repeats):
                    ctx.check_cancelled()
                    if (item_id, r) in existing:
                        done += 1
                        continue
                    ctx.update(done, total, f"{label}: question {item_ids.index(item_id) + 1}/{len(item_ids)}, run {r + 1}/{repeats}")
                    with session_scope() as s:
                        exp = s.get(Experiment, exp_id)
                        bq = s.get(BenchmarkQuestion, item_id)
                        assert exp and bq and bq.snapshot
                        tpl = s.get(PromptTemplate, exp.prompt_template_id)
                        context = ""
                        if exp.mode == "education_integrated":
                            subj = bq.snapshot.get("subject") or ""
                            if subj not in retriever:
                                retriever[subj] = Retriever.build(s, subj or None)
                            hits = retriever[subj].search(bq.snapshot.get("question_text", ""), cfg.get("retrieval_k", 3))
                            context = "\n---\n".join(f"[{h.doc_id} p{h.page}] {h.text.strip()}" for h in hits)
                        msgs = render(tpl, bq.snapshot, context)  # type: ignore[arg-type]
                        p = params.model_copy()
                        if cfg.get("vary_seed_per_repeat") and p.seed is not None:
                            p.seed = p.seed + r
                        resp = ModelResponse(experiment_id=exp_id, experiment_model_id=em_id, benchmark_question_id=item_id,
                                             repeat_index=r, prompt="\n\n".join(f"[{x['role']}]\n{x['content']}" for x in msgs),
                                             seed=p.seed, status="ok", started_at=utcnow(),
                                             inference_provider=(provider.kind if provider is not None else runtime_name),
                                             n_ctx=p.n_ctx, generation_settings=p.model_dump(),
                                             real_inference=False, review_status="pending")
                        if provider is None:
                            resp.status, resp.error = "runtime_failure", f"Model failed to load: {load_error}"
                        else:
                            try:
                                g = provider.chat(msgs, p, cfg.get("timeout_s", 300))
                                resp.response_text = g.text
                                resp.ttft_ms, resp.latency_ms = g.ttft_ms, g.latency_ms
                                resp.completion_tokens, resp.tokens_per_s, resp.peak_rss_mb = g.completion_tokens, g.tokens_per_s, g.peak_rss_mb
                                if not g.text.strip():
                                    resp.status = "empty"
                                resp.real_inference = bool(provider.kind != "mock" and resp.status == "ok" and g.text.strip())
                            except ProviderTimeout as e:
                                resp.status, resp.error = "timeout", str(e)
                            except ProviderError as e:
                                resp.status, resp.error = "runtime_failure", str(e)
                        resp.finished_at = utcnow()
                        if resp.status in ("timeout", "runtime_failure"):
                            failures += 1
                        s.add(resp)
                        s.flush()
                        try:
                            evaluate_response(s, resp, exp, judge_cache)
                        except Exception as e:  # evaluation never loses the response
                            log.exception("evaluation failed")
                            s.add(EvaluationResult(response_id=resp.id, method="none", outcome="evaluation_failure",
                                                   max_score=bq.snapshot.get("marks"), explanation=f"{type(e).__name__}: {e}"))
                    done += 1
                    # a crashed llama-server is restarted for the next question (and recorded)
                    if provider is not None and getattr(provider, "kind", "") == "llamacpp_server" and not provider.server.alive:  # type: ignore[attr-defined]
                        with session_scope() as s:
                            s.add(HardwareMeasurement(experiment_model_id=em_id, metric="crash", value=1, unit="count",
                                                      note="llama-server exited during generation; restarting"))
                            m = s.get(LLMModel, s.get(ExperimentModel, em_id).model_id)  # type: ignore[union-attr]
                            try:
                                from ..modellab.service import provider_for_model

                                provider, _ = provider_for_model(s, m, params)  # type: ignore[arg-type]
                            except ProviderError as e:
                                provider, load_error = None, str(e)
            with session_scope() as s:
                em = s.get(ExperimentModel, em_id)
                if em and em.status == "running":
                    em.status = "completed"
    except JobCancelled:
        _set_status(exp_id, "cancelled")
        raise
    except Exception:
        _set_status(exp_id, "failed")
        raise
    finally:
        loaded_models.unload()
    with session_scope() as s:
        exp = s.get(Experiment, exp_id)
        assert exp is not None
        exp.status = "completed" if failures == 0 else "completed_with_failures"
        exp.finished_at = utcnow()
    return {"responses": done, "failures": failures, "message": f"{done} responses recorded, {failures} runtime failures/timeouts"}


def _experiment_external(session: Session, exp: Experiment) -> dict[str, Any] | None:
    models = [session.get(LLMModel, em.model_id) for em in exp.models]
    j = session.get(ProviderConfig, exp.judge_provider_id) if exp.judge_provider_id else None
    j2 = session.get(ProviderConfig, exp.second_judge_provider_id) if exp.second_judge_provider_id else None
    return external_processing_snapshot(session, [m for m in models if m is not None],
                                        [("judge", j), ("second_judge", j2)], BENCHMARK_EXTERNAL_DATA)


def require_external_consent(session: Session, exp: Experiment) -> None:
    """With the global switch off nothing is transmitted, so only demand per-run consent when
    external processing is actually possible for this experiment."""
    external = _experiment_external(session, exp)
    if external is None or not get_settings().external_ai_enabled:
        return
    if not exp.config.get("external_consent"):
        raise ExperimentError(
            f"This experiment has no recorded consent to send {external['data']} to {describe_external(external)}. "
            "Create a new experiment with per-run consent after selecting the external providers.")


def start_experiment(session: Session, exp_id: str) -> str:
    from ..jobs import submit

    exp = session.get(Experiment, exp_id)
    if not exp:
        raise ExperimentError("Experiment not found")
    if exp.status == "running":
        raise ExperimentError("Already running")
    require_external_consent(session, exp)
    for vid in exp.benchmark_version_ids:
        v = session.get(BenchmarkVersion, vid)
        if v is None or v.status == "draft":
            raise ExperimentError("Benchmark version is not published")
    exp.status = "queued"
    session.flush()
    jid = submit("experiments.run", {"experiment_id": exp_id}, resumable=True, resource_key="inference", message=f"Experiment {exp.name}",
                 session=session)
    exp.job_id = jid
    return jid


@handler("experiments.rejudge")
def _job_rejudge(ctx: JobContext) -> dict[str, Any]:
    """Re-run evaluation for responses that are pending/failed (e.g. after configuring a judge).
    Previous results are kept (is_current=False) for history."""
    exp_id = ctx.params["experiment_id"]
    outcomes = ctx.params.get("outcomes") or ["pending_review", "evaluation_failure"]
    cache: dict[str, Any] = {}
    with session_scope() as s:
        exp = s.get(Experiment, exp_id)
        assert exp is not None
        if ctx.params.get("judge_provider_id"):
            jc = s.get(ProviderConfig, ctx.params["judge_provider_id"])
            exp.config = {**exp.config, "judge": _provider_snapshot(jc),
                          "judge_changed_at": utcnow().isoformat()}
        ids = [r.id for r in s.scalars(select(ModelResponse).where(ModelResponse.experiment_id == exp_id))]
    n = 0
    for i, rid in enumerate(ids):
        ctx.check_cancelled()
        ctx.update(i, len(ids), "Re-evaluating")
        with session_scope() as s:
            cur = s.scalar(select(EvaluationResult).where(EvaluationResult.response_id == rid, EvaluationResult.role == "primary",
                                                          EvaluationResult.is_current.is_(True)))
            if cur and cur.outcome not in outcomes:
                continue
            if s.scalar(select(EvaluationResult.id).where(EvaluationResult.response_id == rid, EvaluationResult.role == "human")):
                continue  # human marks are authoritative
            exp = s.get(Experiment, exp_id)
            evaluate_response(s, s.get(ModelResponse, rid), exp, cache)  # type: ignore[arg-type]
            n += 1
    return {"re_evaluated": n, "message": f"Re-evaluated {n} responses"}


def human_mark(session: Session, response_id: str, score: float, comment: str | None, criteria: list[dict[str, Any]] | None = None,
               calibration: bool = False) -> EvaluationResult:
    resp = session.get(ModelResponse, response_id)
    if not resp:
        raise ExperimentError("Response not found")
    bq = session.get(BenchmarkQuestion, resp.benchmark_question_id)
    marks = float((bq.snapshot or {}).get("marks") or 0)  # type: ignore[union-attr]
    if not 0 <= score <= marks:
        raise ExperimentError(f"Score must be between 0 and {marks:g}")
    role = "calibration" if calibration else "human"
    ev = EvaluationResult(response_id=response_id, role=role, method="human", outcome=outcome_for(score, marks), score=score,
                          max_score=marks, explanation=comment, dimension_scores={"correctness": score / marks if marks else 0.0},
                          confidence=1.0)
    for c in criteria or []:
        ev.criteria.append(CriterionScore(criterion_id=c["criterion_id"], awarded=float(c["awarded"]), max_marks=float(c.get("max_marks", 0)),
                                          comment=c.get("comment")))
    session.add(ev)
    session.flush()  # assigns ev.id before retiring older human marks
    if not calibration:  # adjudication: the human mark becomes the scored result
        for old in session.scalars(select(EvaluationResult).where(EvaluationResult.response_id == response_id, EvaluationResult.role == "human",
                                                                  EvaluationResult.id != ev.id)):
            old.is_current = False
    audit(session, f"evaluation.{role}_mark", "model_response", response_id, score=score)
    return ev


def judge_agreement(session: Session, judge_provider_id: str | None = None,
                    workspace_id: str | None = None) -> dict[str, Any]:
    """Agreement between AI judge (primary/second) and human/calibration marks on the same responses."""
    allowed: set[str] | None = None
    if workspace_id:
        from ..platform import workspaces

        default_id = workspaces.default_workspace(session).id
        exp_ids = [e.id for e in session.scalars(select(Experiment))
                   if (e.workspace_id or default_id) == workspace_id]
        allowed = {rid for rid in session.scalars(
            select(ModelResponse.id).where(ModelResponse.experiment_id.in_(exp_ids)))} if exp_ids else set()
    human = {}
    for ev in session.scalars(select(EvaluationResult).where(EvaluationResult.role.in_(["human", "calibration"]))):
        if allowed is not None and ev.response_id not in allowed:
            continue
        human[ev.response_id] = ev
    pairs = []
    for ev in session.scalars(select(EvaluationResult).where(EvaluationResult.method == "judge", EvaluationResult.score.is_not(None))):
        if allowed is not None and ev.response_id not in allowed:
            continue
        if judge_provider_id and ev.judge_provider_id != judge_provider_id:
            continue
        h = human.get(ev.response_id)
        if h and h.max_score:
            pairs.append((ev.score / h.max_score, h.score / h.max_score, ev.outcome, h.outcome, ev.judge_model, ev.score, h.score))
    if not pairs:
        return {"pairs": 0, "note": "Mark some judged responses by hand (Results > question view) to measure judge agreement."}
    j = [p[0] for p in pairs]
    hh = [p[1] for p in pairs]
    mad = statistics.mean(abs(a - b) for a, b in zip(j, hh))
    exact = sum(1 for p in pairs if abs(p[5] - p[6]) < 1e-9) / len(pairs)
    within1 = sum(1 for p in pairs if abs(p[5] - p[6]) <= 1) / len(pairs)
    corr = statistics.correlation(j, hh) if len(pairs) > 2 and len(set(j)) > 1 and len(set(hh)) > 1 else None
    cats = ["correct", "partially_correct", "incorrect"]
    po = sum(1 for p in pairs if p[2] == p[3]) / len(pairs)
    pe = sum((sum(1 for p in pairs if p[2] == c) / len(pairs)) * (sum(1 for p in pairs if p[3] == c) / len(pairs)) for c in cats)
    kappa = (po - pe) / (1 - pe) if pe < 1 else None
    large = sum(1 for a, b in zip(j, hh) if abs(a - b) > 0.25)
    return {"pairs": len(pairs), "mean_abs_diff_fraction": round(mad, 3), "exact_score_agreement": round(exact, 3),
            "within_one_mark": round(within1, 3), "pearson_r": round(corr, 3) if corr is not None else None,
            "outcome_kappa": round(kappa, 3) if kappa is not None else None, "large_disagreements": large,
            "judges": sorted({p[4] for p in pairs if p[4]})}
