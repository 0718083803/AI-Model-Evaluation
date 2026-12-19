"""Universal (dataset-driven) experiment creation and resumable execution.

This path reuses the model registry, provider adapters, hardware gate, job system and
Experiment/ExperimentModel records, while storing responses in separate generic tables.
The benchmark-suite runner is untouched.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import __version__
from ..config import GenerationDefaults, get_settings
from ..db import session_scope, utcnow
from ..evaluation.judge import JUDGE_PROMPT_VERSION
from ..jobs import JobCancelled, JobContext, handler, submit
from ..orm import (
    EVALUATION_METHODS, AuditRecord, Dataset, DatasetRecord, DatasetVersion, Experiment, ExperimentModel, GenericEvaluation,
    GenericResponse, HardwareMeasurement, LLMModel, ProviderConfig, audit,
)
from ..providers.base import ProviderError, ProviderTimeout
from ..providers.llamacpp import loaded_models
from ..providers.registry import describe_external, external_processing_snapshot
from . import dataset_service, evaluators, workspaces

log = logging.getLogger(__name__)

DATASET_EXTERNAL_DATA = "the selected dataset questions, prompts and approved reference answers"


class GenericExperimentError(ValueError):
    pass


def _normalise(text: str | None) -> str:
    return " ".join(str(text or "").lower().split())


def _judge_is_independent(cfg: ProviderConfig | None, model: LLMModel) -> bool:
    if cfg is None:
        return True
    if model.provider_config_id and cfg.id == model.provider_config_id:
        return False
    names = {_normalise(cfg.model_name), _normalise(cfg.name)}
    candidates = {_normalise(model.remote_model_name), _normalise(model.name)}
    if names & candidates - {""}:
        return False
    return True


def _provider_snapshot(cfg: ProviderConfig | None) -> dict[str, Any] | None:
    if cfg is None:
        return None
    return {"id": cfg.id, "name": cfg.name, "kind": cfg.kind, "model_name": cfg.model_name,
            "base_url": cfg.base_url, "is_external": cfg.is_external}


def _model_ok(session: Session, m: LLMModel) -> str | None:
    if m.runtime == "mock":
        return None
    if m.verification_status in ("unsupported_format", "retired"):
        return f"Model '{m.name}' is not usable (status {m.verification_status})"
    if m.runtime == "ollama":
        return None
    if m.runtime == "openai_compat" and m.provider_config_id:
        cfg = session.get(ProviderConfig, m.provider_config_id)
        if cfg is None or not cfg.base_url:
            return f"Model '{m.name}' has no usable provider configuration"
        return None
    from ..modellab.service import model_file

    mf = model_file(m)
    if mf is None or mf.status != "present":
        return f"Model '{m.name}' is not installed (model file missing)"
    if not mf.path or not Path(mf.path).is_file():
        return f"Model '{m.name}' file is missing from disk"
    return None


def create_experiment(session: Session, data: dict[str, Any]) -> Experiment:
    v = session.get(DatasetVersion, data["dataset_version_id"])
    if v is None:
        raise GenericExperimentError("Dataset version not found")
    ds = session.get(Dataset, v.dataset_id)
    assert ds is not None
    ws = workspaces.resolve(session, data.get("workspace_id") or ds.workspace_id)
    if ws.id != ds.workspace_id:
        raise GenericExperimentError("Dataset belongs to a different workspace")
    if v.status != "frozen":
        raise GenericExperimentError("Only frozen dataset versions can be evaluated. Freeze the version first.")
    models: list[LLMModel] = []
    for mid in data.get("model_ids") or []:
        m = session.get(LLMModel, mid)
        if m is None:
            raise GenericExperimentError(f"Unknown model {mid}")
        problem = _model_ok(session, m)
        if problem:
            raise GenericExperimentError(problem)
        models.append(m)
    if not models:
        raise GenericExperimentError("Select at least one model")
    if len({m.id for m in models}) != len(models):
        raise GenericExperimentError("A model was selected more than once")
    split = data.get("split", "test")
    if split not in ("train", "dev", "validation", "test", "all"):
        raise GenericExperimentError("Invalid split")
    recs = list(session.scalars(select(DatasetRecord).where(DatasetRecord.version_id == v.id)))
    selected = [r for r in recs if split == "all" or r.split == split]
    if not selected:
        raise GenericExperimentError(f"No records are assigned to split '{split}'. Assign splits or choose 'all'.")
    s = get_settings()
    judge_id = data.get("judge_provider_id") or None
    jcfg = session.get(ProviderConfig, judge_id) if judge_id else None
    if judge_id and jcfg is None:
        raise GenericExperimentError("Judge provider configuration not found")
    external = external_processing_snapshot(session, models, [("judge", jcfg)], DATASET_EXTERNAL_DATA)
    if external is not None and s.external_ai_enabled and not data.get("external_consent"):
        raise GenericExperimentError(
            f"This experiment would send {external['data']} to {describe_external(external)}. "
            "Confirm per-run consent (external_consent=true) or choose local providers. External AI is enabled in Settings.")
    for m in models:
        if jcfg and not _judge_is_independent(jcfg, m):
            raise GenericExperimentError(
                f"The judge configuration matches model '{m.name}'. A model may not judge its own outputs; choose an independent judge.")
    params = GenerationDefaults.model_validate({**s.generation_defaults.model_dump(), **(data.get("generation") or {})})
    repeats = max(1, min(int(data.get("repeats", 1)), 20))
    task_type = v.schema_json.get("task_type") or ds.task_type
    eval_cfg = {**dict((v.schema_json or {}).get("evaluation") or dataset_service.default_evaluation(task_type)),
                **(data.get("evaluation") or {})}
    if eval_cfg.get("method") not in EVALUATION_METHODS:
        raise GenericExperimentError(f"Unknown evaluation method '{eval_cfg.get('method')}'")
    exp = Experiment(
        name=data["name"], description=data.get("description"), workspace_id=ws.id, dataset_version_id=v.id,
        task_type=task_type, evaluation_config=eval_cfg, mode="dataset", split=split, repeats=repeats,
        benchmark_version_ids=[], benchmark_weights={}, prompt_template_id=None, scoring_profile_id=None,
        judge_provider_id=jcfg.id if jcfg else None, second_judge_provider_id=None, status="draft",
    )
    exp.config = {
        "kind": "dataset",
        "app_version": __version__,
        "generation": params.model_dump(),
        "vary_seed_per_repeat": bool(data.get("vary_seed_per_repeat", False)),
        "timeout_s": float(data.get("timeout_s") or s.default_request_timeout_s),
        "measure_hardware": bool(data.get("measure_hardware", True)),
        "external_consent": bool(data.get("external_consent", False)),
        "external_processing": external,
        "blind": bool(data.get("blind", False)),
        "judge": _provider_snapshot(jcfg),
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
        "system_prompt": data.get("system_prompt") or evaluators.system_instruction(v.schema_json),
        "dataset": {
            "id": ds.id, "name": ds.name, "version_id": v.id, "version": v.version,
            "task_type": task_type, "schema": dict(v.schema_json or {}),
            "source": dict(v.source or {}), "split_counts": dict((v.stats or {}).get("splits") or {}),
            "record_count": v.record_count, "selected_records": len(selected),
        },
        "evaluation": eval_cfg,
        "created_at": utcnow().isoformat(),
    }
    for i, m in enumerate(models, 1):
        exp.models.append(ExperimentModel(
            model_id=m.id, blind_label=f"Candidate-{i}", params=params.model_dump(),
            model_snapshot={"id": m.id, "name": m.name, "version": m.version, "runtime": m.runtime,
                            "quantization": m.quantization, "architecture": m.architecture,
                            "parameter_count": m.parameter_count, "file_format": m.file_format,
                            "remote_model_name": m.remote_model_name, "provider_config_id": m.provider_config_id,
                            "size_bytes": sum((f.size_bytes or 0) for f in m.files),
                            "sha256": [f.sha256 for f in m.files], "is_dry_run": m.runtime == "mock"},
        ))
    session.add(exp)
    session.flush()
    audit(session, "experiment.create_dataset", "experiment", exp.id, dataset_version_id=v.id,
          workspace_id=ws.id, models=len(models), split=split)
    return exp


def _build_messages(exp: Experiment, record: DatasetRecord) -> list[dict[str, str]]:
    schema = (exp.config.get("dataset") or {}).get("schema") or {}
    system = exp.config.get("system_prompt") or evaluators.system_instruction(schema)
    user = evaluators.extract_prompt(record, schema)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _current_external(session: Session, exp: Experiment) -> dict[str, Any] | None:
    models = [session.get(LLMModel, em.model_id) for em in exp.models]
    judge = session.get(ProviderConfig, exp.judge_provider_id) if exp.judge_provider_id else None
    return external_processing_snapshot(session, models, [("judge", judge)], DATASET_EXTERNAL_DATA)


def _require_consent(session: Session, exp: Experiment) -> None:
    """The global switch is authoritative: with it off nothing is transmitted, so consent is moot.
    With it on, an external target requires consent recorded for THIS experiment."""
    external = _current_external(session, exp)
    if external is None or not get_settings().external_ai_enabled:
        return
    if not exp.config.get("external_consent"):
        raise GenericExperimentError(
            f"This experiment has no recorded consent to send {external['data']} to {describe_external(external)}. "
            "Create a new experiment with per-run consent after selecting the external providers.")


def start_experiment(session: Session, exp_id: str) -> str:
    exp = session.get(Experiment, exp_id)
    if exp is None or not exp.dataset_version_id:
        raise GenericExperimentError("Not a dataset experiment")
    if exp.mode == "remote_cloud":
        raise GenericExperimentError("Remote cloud experiments are completed by importing notebook results; "
                                     "they never run inference on this computer.")
    if exp.status == "running" or exp.status == "queued":
        raise GenericExperimentError("Experiment is already running")
    if exp.status in ("completed", "completed_with_failures"):
        raise GenericExperimentError("Completed results are immutable. Duplicate the experiment to run it again.")
    _require_consent(session, exp)
    v = session.get(DatasetVersion, exp.dataset_version_id)
    if v is None or v.status != "frozen":
        raise GenericExperimentError("The dataset version is not frozen")
    exp.status = "queued"
    session.flush()
    jid = submit("generic_experiments.run", {"experiment_id": exp_id}, resumable=True, resource_key="inference",
                 message=f"Dataset experiment {exp.name}", session=session)
    exp.job_id = jid
    return jid


def _record_ids(session: Session, exp: Experiment) -> list[str]:
    ids = list(session.scalars(select(DatasetRecord.id).where(DatasetRecord.version_id == exp.dataset_version_id).order_by(DatasetRecord.id)))
    if exp.split != "all":
        good = {r.id for r in session.scalars(select(DatasetRecord).where(DatasetRecord.version_id == exp.dataset_version_id,
                                                                         DatasetRecord.split == exp.split))}
        ids = [i for i in ids if i in good]
    return ids


def _evaluate(session: Session, resp: GenericResponse, exp: Experiment, record: DatasetRecord,
              judge_cache: dict[str, Any], model: LLMModel) -> GenericEvaluation:
    for old in session.scalars(select(GenericEvaluation).where(GenericEvaluation.response_id == resp.id,
                                                               GenericEvaluation.role == "primary", GenericEvaluation.is_current.is_(True))):
        old.is_current = False
    schema = dict((exp.config.get("dataset") or {}).get("schema") or {})
    schema["evaluation"] = {**(schema.get("evaluation") or {}), **(exp.evaluation_config or {})}
    record_eval = (record.metadata_json or {}).get("evaluation")
    if isinstance(record_eval, dict):
        schema["evaluation"] = {**schema["evaluation"], **record_eval}
    jcfg = session.get(ProviderConfig, exp.judge_provider_id) if exp.judge_provider_id else None
    independent = _judge_is_independent(jcfg, model)
    judge_provider = None
    if jcfg is not None and independent:
        allowed = not jcfg.is_external or (bool(exp.config.get("external_consent")) and get_settings().external_ai_enabled)
        if allowed:
            if jcfg.id not in judge_cache:
                try:
                    from ..providers.registry import build_provider

                    judge_cache[jcfg.id] = build_provider(jcfg)
                except ProviderError as e:
                    judge_cache[jcfg.id] = e
            if not isinstance(judge_cache[jcfg.id], Exception):
                judge_provider = judge_cache[jcfg.id]
    try:
        verdict = evaluators.evaluate(record, schema, resp.response_text or "", status=resp.status,
                                      judge_provider=judge_provider, judge_identity=evaluators.judge_snapshot_identity(jcfg),
                                      judge_independent=independent)
    except Exception as e:  # an evaluator bug must not lose the response
        log.exception("generic evaluation failed")
        verdict = evaluators.Verdict(False, "none", "evaluation_failure", None, None,
                                     f"{type(e).__name__}: {e}", needs_human_review=True)
    ev = GenericEvaluation(
        response_id=resp.id, role="primary", method=verdict.method,
        evaluator="judge-v1" if verdict.method == "judge" else "deterministic-v1",
        evaluator_version="1", outcome=verdict.outcome, score=verdict.score, max_score=verdict.max_score,
        dimension_scores=verdict.raw.get("dimensions", {}) if isinstance(verdict.raw.get("dimensions"), dict) else {},
        explanation=verdict.explanation, confidence=verdict.confidence,
        needs_human_review=verdict.needs_human_review, raw=verdict.raw,
    )
    session.add(ev)
    return ev


@handler("generic_experiments.run")
def _job_run(ctx: JobContext) -> dict[str, Any]:
    exp_id = ctx.params["experiment_id"]
    with session_scope() as s:
        exp = s.get(Experiment, exp_id)
        if exp is None or not exp.dataset_version_id:
            raise GenericExperimentError("Dataset experiment not found")
        _require_consent(s, exp)
        exp.status = "running"
        exp.started_at = exp.started_at or utcnow()
        em_ids = [em.id for em in exp.models]
        record_ids = _record_ids(s, exp)
        repeats = exp.repeats
        cfg = dict(exp.config)
    params = GenerationDefaults.model_validate(cfg["generation"])
    total = len(em_ids) * len(record_ids) * repeats
    done = 0
    runtime_failures = 0
    evaluation_failures = 0
    judge_cache: dict[str, Any] = {}
    try:
        for em_id in em_ids:
            with session_scope() as s:
                em = s.get(ExperimentModel, em_id)
                assert em is not None
                model = s.get(LLMModel, em.model_id)
                assert model is not None
                existing = {(r.dataset_record_id, r.repeat_index) for r in s.scalars(
                    select(GenericResponse).where(GenericResponse.experiment_model_id == em_id))}
                if len(existing) >= len(record_ids) * repeats:
                    done += len(existing)
                    em.status = "completed"
                    continue
                em.status = "running"
                label = em.blind_label
                try:
                    from ..modellab.service import provider_for_model

                    provider, load_ms = provider_for_model(s, model, params)
                    if load_ms is not None:
                        em.load_time_ms = load_ms
                        s.add(HardwareMeasurement(experiment_model_id=em_id, metric="load_time", value=load_ms, unit="ms"))
                    if model.runtime == "llamacpp_server":
                        srv = loaded_models.current["server"] if loaded_models.current else None
                        if srv and srv.idle_rss_mb:
                            s.add(HardwareMeasurement(experiment_model_id=em_id, metric="idle_rss", value=srv.idle_rss_mb, unit="MB"))
                        em.runtime_info = {"runtime": "llama.cpp llama-server", "binary": get_settings().llama_server_path,
                                           "args": srv.args() if srv else None}
                    else:
                        em.runtime_info = {"runtime": model.runtime}
                    load_error = None
                except ProviderError as e:
                    em.status, em.error = "load_failed", str(e)
                    provider, load_error = None, str(e)
            for record_id in record_ids:
                for r in range(repeats):
                    ctx.check_cancelled()
                    if (record_id, r) in existing:
                        done += 1
                        continue
                    ctx.update(done, total, f"{label}: record {record_ids.index(record_id) + 1}/{len(record_ids)}, run {r + 1}/{repeats}")
                    with session_scope() as s:
                        exp = s.get(Experiment, exp_id)
                        record = s.get(DatasetRecord, record_id)
                        assert exp is not None and record is not None
                        msgs = _build_messages(exp, record)
                        p = params.model_copy()
                        if cfg.get("vary_seed_per_repeat") and p.seed is not None:
                            p.seed = p.seed + r
                        resp = GenericResponse(
                            experiment_id=exp_id, experiment_model_id=em_id, dataset_record_id=record_id, repeat_index=r,
                            prompt="\n\n".join(f"[{x['role']}]\n{x['content']}" for x in msgs), seed=p.seed, status="ok",
                            started_at=utcnow(), inference_provider=(provider.kind if provider is not None else model.runtime),
                            n_ctx=p.n_ctx, generation_settings=p.model_dump(), real_inference=False, review_status="pending",
                        )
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
                            runtime_failures += 1
                        s.add(resp)
                        s.flush()
                        ev = _evaluate(s, resp, exp, record, judge_cache, model)
                        if ev.outcome == "evaluation_failure":
                            evaluation_failures += 1
                    done += 1
                    if provider is not None and getattr(provider, "kind", "") == "llamacpp_server" and not provider.server.alive:  # type: ignore[attr-defined]
                        with session_scope() as s:
                            s.add(HardwareMeasurement(experiment_model_id=em_id, metric="crash", value=1, unit="count",
                                                      note="llama-server exited during generation; restarting"))
                            try:
                                from ..modellab.service import provider_for_model

                                mdl = s.get(LLMModel, em.model_id)
                                if mdl is None:
                                    raise ProviderError("Model not found")
                                provider, _ = provider_for_model(s, mdl, params)
                            except ProviderError as e:
                                provider, load_error = None, str(e)
            with session_scope() as s:
                em = s.get(ExperimentModel, em_id)
                if em and em.status == "running":
                    em.status = "completed"
    except JobCancelled:
        with session_scope() as s:
            exp = s.get(Experiment, exp_id)
            if exp:
                exp.status = "cancelled"
                exp.finished_at = utcnow()
        raise
    except Exception:
        with session_scope() as s:
            exp = s.get(Experiment, exp_id)
            if exp:
                exp.status = "failed"
                exp.finished_at = utcnow()
        raise
    finally:
        loaded_models.unload()
    with session_scope() as s:
        exp = s.get(Experiment, exp_id)
        assert exp is not None
        exp.status = "completed" if runtime_failures == 0 else "completed_with_failures"
        exp.finished_at = utcnow()
        exp.config = {**exp.config, "finished_at": exp.finished_at.isoformat(),
                      "runtime_failures": runtime_failures, "evaluation_failures": evaluation_failures}
    return {"responses": done, "runtime_failures": runtime_failures, "evaluation_failures": evaluation_failures,
            "message": f"{done} responses recorded; {runtime_failures} runtime failures/timeouts"}


def _add_human_evaluation(session: Session, resp: GenericResponse, score: float,
                          comment: str | None, reviewer: str | None, calibration: bool) -> GenericEvaluation:
    exp = session.get(Experiment, resp.experiment_id)
    assert exp is not None
    max_score = float((exp.evaluation_config or {}).get("max_score", 1.0) or 1.0)
    if not 0 <= score <= max_score:
        raise GenericExperimentError(f"Score must be between 0 and {max_score:g}")
    role = "calibration" if calibration else "human"
    ev = GenericEvaluation(response_id=resp.id, role=role, method="human", evaluator="human", evaluator_version="1",
                           outcome=("correct" if score >= max_score - 1e-9 else ("incorrect" if score <= 1e-9 else "partially_correct")),
                           score=score, max_score=max_score, explanation=comment, reviewer=reviewer or "local-user", confidence=1.0)
    session.add(ev)
    session.flush()
    if not calibration:
        for old in session.scalars(select(GenericEvaluation).where(GenericEvaluation.response_id == resp.id,
                                                                   GenericEvaluation.role == "human",
                                                                   GenericEvaluation.id != ev.id)):
            old.is_current = False
    audit(session, f"evaluation.{role}_mark_dataset", "generic_response", resp.id, score=score)
    return ev


def human_mark(session: Session, response_id: str, score: float, comment: str | None = None,
               reviewer: str | None = None, calibration: bool = False) -> GenericEvaluation:
    resp = session.get(GenericResponse, response_id)
    if resp is None:
        raise GenericExperimentError("Response not found")
    return _add_human_evaluation(session, resp, score, comment, reviewer, calibration)


def review_status(session: Session, response_id: str, status: str, comment: str | None = None) -> GenericResponse:
    if status not in ("pending", "accepted", "rejected", "needs_correction"):
        raise GenericExperimentError("Invalid review status")
    resp = session.get(GenericResponse, response_id)
    if resp is None:
        raise GenericExperimentError("Response not found")
    resp.review_status = status
    resp.review_comment = comment
    resp.reviewed_at = utcnow() if status != "pending" else None
    audit(session, "generic_response.review", "generic_response", response_id, status=status)
    return resp


def review_with_mark(session: Session, response_id: str, status: str, comment: str | None = None,
                     score: float | None = None, reviewer: str | None = None,
                     calibration: bool = False) -> tuple[GenericResponse, GenericEvaluation | None]:
    """Save a human mark and review status in one transaction; either both succeed or neither does."""
    if status not in ("pending", "accepted", "rejected", "needs_correction"):
        raise GenericExperimentError("Invalid review status")
    resp = session.get(GenericResponse, response_id)
    if resp is None:
        raise GenericExperimentError("Response not found")
    ev = _add_human_evaluation(session, resp, score, comment, reviewer, calibration) if score is not None else None
    resp.review_status = status
    resp.review_comment = comment
    resp.reviewed_at = utcnow() if status != "pending" else None
    audit(session, "generic_response.review", "generic_response", response_id, status=status,
          with_mark=score is not None)
    session.flush()
    return resp, ev


@handler("generic_experiments.rejudge")
def _job_rejudge(ctx: JobContext) -> dict[str, Any]:
    """Re-run the configured evaluator on stored responses. Generation output is never changed."""
    exp_id = ctx.params["experiment_id"]
    wanted = set(ctx.params.get("outcomes") or [])
    with session_scope() as s:
        exp = s.get(Experiment, exp_id)
        if exp is None or not exp.dataset_version_id:
            raise GenericExperimentError("Dataset experiment not found")
        resp_ids = []
        for resp in s.scalars(select(GenericResponse).where(GenericResponse.experiment_id == exp_id)):
            if resp.status not in ("ok", "empty"):
                continue
            ev = _effective_evaluation(s, resp.id)
            if wanted and (ev is None or ev.outcome not in wanted):
                continue
            resp_ids.append(resp.id)
    judge_cache: dict[str, Any] = {}
    done = 0
    for rid in resp_ids:
        ctx.check_cancelled()
        with session_scope() as s:
            resp = s.get(GenericResponse, rid)
            exp = s.get(Experiment, resp.experiment_id) if resp else None
            em = s.get(ExperimentModel, resp.experiment_model_id) if resp else None
            record = s.get(DatasetRecord, resp.dataset_record_id) if resp else None
            model = s.get(LLMModel, em.model_id) if em else None
            if resp is None or exp is None or em is None or record is None or model is None:
                continue
            _evaluate(s, resp, exp, record, judge_cache, model)
            done += 1
        ctx.update(done, len(resp_ids), f"Re-evaluated {done}/{len(resp_ids)}")
    return {"rejudged": done}


def _effective_evaluation(session: Session, response_id: str) -> GenericEvaluation | None:
    human = list(session.scalars(select(GenericEvaluation).where(
        GenericEvaluation.response_id == response_id, GenericEvaluation.role == "human", GenericEvaluation.is_current.is_(True))))
    if human:
        return max(human, key=lambda e: e.created_at)
    prim = list(session.scalars(select(GenericEvaluation).where(
        GenericEvaluation.response_id == response_id, GenericEvaluation.role == "primary", GenericEvaluation.is_current.is_(True))))
    return max(prim, key=lambda e: e.created_at) if prim else None


def rejudge_experiment(session: Session, exp: Experiment, outcomes: list[str] | None = None) -> str:
    if not exp.dataset_version_id:
        raise GenericExperimentError("Not a dataset experiment")
    return submit("generic_experiments.rejudge", {"experiment_id": exp.id, "outcomes": outcomes or []},
                  resource_key="judge", message=f"Re-evaluate {exp.name}", session=session)


def duplicate_experiment(session: Session, exp: Experiment, name: str | None = None) -> Experiment:
    if not exp.dataset_version_id:
        raise GenericExperimentError("Not a dataset experiment")
    if exp.mode == "remote_cloud":
        raise GenericExperimentError("Remote cloud runs cannot be duplicated locally; prepare a new remote run "
                                     "from the frozen dataset version instead.")
    data = {
        "name": name or f"{exp.name} (copy)", "description": exp.description, "workspace_id": exp.workspace_id,
        "dataset_version_id": exp.dataset_version_id, "split": exp.split, "repeats": exp.repeats,
        "generation": dict(exp.config.get("generation") or {}),
        "judge_provider_id": exp.judge_provider_id,
        "external_consent": bool(exp.config.get("external_consent")), "blind": bool(exp.config.get("blind")),
        "system_prompt": exp.config.get("system_prompt"),
        "vary_seed_per_repeat": bool(exp.config.get("vary_seed_per_repeat")),
        "timeout_s": exp.config.get("timeout_s"), "measure_hardware": bool(exp.config.get("measure_hardware", True)),
        "model_ids": [em.model_id for em in exp.models],
    }
    return create_experiment(session, data)
