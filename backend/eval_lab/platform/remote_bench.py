"""Remote cloud benchmarking: prepare portable bundles and import validated results.

The Nexora application never exposes an inference endpoint. A bundle is written locally,
uploaded to a cloud notebook by the user, and the result JSONL is imported back. Import
re-checks the bundle checksum, dataset hash, record IDs, prompt hashes, model revision and
response coverage before storing anything, so a stale or edited file cannot be accepted as
real inference. Evaluation runs locally on the imported text.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import GenerationDefaults, data_dir, get_settings
from ..db import new_id, utcnow
from ..orm import (
    EVALUATION_METHODS, Dataset, DatasetRecord, DatasetVersion, Experiment, ExperimentModel,
    GenericResponse, HardwareMeasurement, LLMModel, audit,
)
from . import dataset_service, evaluators, exporting, subjects, workspaces
from .generic_experiments import _build_messages, _evaluate

log = logging.getLogger(__name__)

BUNDLE_SCHEMA = "nexora.remote_bundle/1"
RESULTS_SCHEMA = "nexora.remote_results/1"
REMOTE_MODE = "remote_cloud"
REMOTE_RUNTIME = "remote_cloud"
MAX_RESULTS_CHARS = 50_000_000

# Pinned official Hugging Face repositories for the Kaggle-only four-model experiment.
# Revisions are commit hashes, not branches. Gated repositories require the user to accept
# the licence and supply a read token in Kaggle Secrets; no mirror or unofficial conversion
# is used. Llama 3.2 1B is deliberately excluded from this catalogue.
CATALOG: tuple[dict[str, Any], ...] = (
    {
        "key": "qwen3-0.6b", "name": "Qwen3 0.6B",
        "repo_id": "Qwen/Qwen3-0.6B",
        "revision": "c1899de289a04d12100db370d81485cdf75e47ca",
        "parameter_count": 600_000_000, "quantization": "bfloat16",
        "licence": "Apache-2.0", "context_length": 32768, "gated": False,
    },
    {
        "key": "gemma-3-1b-it", "name": "Gemma 3 1B IT",
        "repo_id": "google/gemma-3-1b-it",
        "revision": "dcc83ea841ab6100d6b47a070329e1ba4cf78752",
        "parameter_count": 1_000_000_000, "quantization": "bfloat16",
        "licence": "Gemma Terms of Use", "context_length": 32768, "gated": True,
    },
    {
        "key": "qwen2.5-1.5b-instruct", "name": "Qwen2.5 1.5B Instruct",
        "repo_id": "Qwen/Qwen2.5-1.5B-Instruct",
        "revision": "989aa7980e4cf806f80c7fef2b1adb7bc71aa306",
        "parameter_count": 1_540_000_000, "quantization": "bfloat16",
        "licence": "Apache-2.0", "context_length": 32768, "gated": False,
    },
    {
        "key": "smollm2-1.7b-instruct", "name": "SmolLM2 1.7B Instruct",
        "repo_id": "HuggingFaceTB/SmolLM2-1.7B-Instruct",
        "revision": "31b70e2e869a7173562077fd711b654946d38674",
        "parameter_count": 1_700_000_000, "quantization": "bfloat16",
        "licence": "Apache-2.0", "context_length": 8192, "gated": False,
    },
)
CATALOG_BY_KEY = {m["key"]: m for m in CATALOG}


class RemoteBenchError(ValueError):
    pass


def catalog() -> list[dict[str, Any]]:
    return [dict(m) for m in CATALOG]


def _subject_slug(dataset_name: str | None) -> str | None:
    for slug, name in subjects.SUBJECTS:
        if dataset_name == f"Nexora {name} Benchmark":
            return slug
    return None


def _order(records: list[DatasetRecord]) -> list[DatasetRecord]:
    return sorted(records, key=lambda r: (r.external_id or "", r.id))


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _prompt_text(messages: list[dict[str, str]]) -> str:
    return "\n\n".join(f"[{m['role']}]\n{m['content']}" for m in messages)


def _prompt_sha(messages: list[dict[str, str]]) -> str:
    return _sha256(_prompt_text(messages).encode("utf-8"))


def _json_line(obj: dict[str, Any]) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _write_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(content)
    tmp.replace(path)


def run_root() -> Path:
    root = data_dir() / "remote_runs"
    root.mkdir(parents=True, exist_ok=True)
    return root


def bundle_path(exp: Experiment) -> Path:
    bundle = (exp.config or {}).get("bundle") or {}
    name = bundle.get("filename")
    if not name:
        raise RemoteBenchError("This experiment has no remote bundle")
    root = run_root().resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise RemoteBenchError("Invalid bundle path")
    return path


def _remote_model(session: Session, entry: dict[str, Any]) -> LLMModel:
    existing = session.scalar(select(LLMModel).where(
        LLMModel.runtime == REMOTE_RUNTIME, LLMModel.repo_id == entry["repo_id"],
        LLMModel.version == entry["revision"]))
    if existing is not None:
        return existing
    m = LLMModel(
        name=f"{entry['name']} (remote cloud)", publisher=entry["repo_id"].split("/", 1)[0],
        source_type=REMOTE_RUNTIME, runtime=REMOTE_RUNTIME, repo_id=entry["repo_id"],
        version=entry["revision"], remote_model_name=entry["repo_id"], file_format="transformers",
        quantization=entry["quantization"], licence=entry["licence"],
        parameter_count=entry["parameter_count"], context_length=entry["context_length"],
        verification_status="remote_only",
        notes=("Cloud inference target. It is not installed on this computer and its loading is "
               "not verified locally. Results are imported from a user-run remote notebook."),
    )
    session.add(m)
    session.flush()
    audit(session, "model.register_remote_cloud", "model", m.id, repo_id=entry["repo_id"],
          revision=entry["revision"])
    return m


def prepare(session: Session, data: dict[str, Any]) -> Experiment:
    v = session.get(DatasetVersion, data["dataset_version_id"])
    if v is None:
        raise RemoteBenchError("Dataset version not found")
    ds = session.get(Dataset, v.dataset_id)
    assert ds is not None
    ws = workspaces.resolve(session, data.get("workspace_id") or ds.workspace_id)
    if ws.id != ds.workspace_id:
        raise RemoteBenchError("Dataset belongs to a different workspace")
    if v.status != "frozen":
        raise RemoteBenchError("Only frozen dataset versions can be benchmarked remotely. Freeze the version first.")
    keys = list(dict.fromkeys(data.get("model_keys") or []))
    if not keys:
        raise RemoteBenchError("Select at least one remote model")
    unknown = [k for k in keys if k not in CATALOG_BY_KEY]
    if unknown:
        raise RemoteBenchError(f"Unknown remote model key(s): {', '.join(unknown)}")
    split = data.get("split", "test")
    if split not in ("train", "dev", "validation", "test", "all"):
        raise RemoteBenchError("Invalid split")
    all_recs = _order(list(session.scalars(select(DatasetRecord).where(DatasetRecord.version_id == v.id))))
    selected = [r for r in all_recs if split == "all" or r.split == split]
    requested = list(dict.fromkeys(data.get("record_ids") or []))
    if requested:
        wanted = set(requested)
        selected = [r for r in selected if r.id in wanted or (r.external_id or "") in wanted]
        found = {r.id for r in selected} | {r.external_id for r in selected}
        missing_ids = [rid for rid in requested if rid not in found]
        if missing_ids:
            raise RemoteBenchError(
                f"{len(missing_ids)} requested record(s) are not in split '{split}': "
                + ", ".join(missing_ids[:5]))
    if not selected:
        raise RemoteBenchError(f"No records are assigned to split '{split}'")
    not_approved = [r.external_id or r.id for r in selected
                    if str((r.metadata_json or {}).get("verification_status") or "") != subjects.APPROVED]
    if not_approved:
        raise RemoteBenchError(
            "Only questions approved for benchmarking may be exported. "
            f"{len(not_approved)} selected record(s) are not approved, including {not_approved[0]}.")
    settings = get_settings()
    params = GenerationDefaults.model_validate({
        **settings.generation_defaults.model_dump(), **(data.get("generation") or {})})
    repeats = max(1, min(int(data.get("repeats", 1)), 20))
    task_type = v.schema_json.get("task_type") or ds.task_type
    eval_cfg = {**dict((v.schema_json or {}).get("evaluation") or dataset_service.default_evaluation(task_type)),
                **(data.get("evaluation") or {})}
    if eval_cfg.get("method") not in EVALUATION_METHODS:
        raise RemoteBenchError(f"Unknown evaluation method '{eval_cfg.get('method')}'")
    system_prompt = data.get("system_prompt") or evaluators.system_instruction(v.schema_json)
    models = [CATALOG_BY_KEY[k] for k in keys]
    exp = Experiment(
        name=data["name"], description=data.get("description"), workspace_id=ws.id,
        dataset_version_id=v.id, task_type=task_type, evaluation_config=eval_cfg,
        mode=REMOTE_MODE, split=split, repeats=repeats, benchmark_version_ids=[], benchmark_weights={},
        prompt_template_id=None, scoring_profile_id=None, judge_provider_id=None,
        second_judge_provider_id=None, status="prepared",
    )
    dataset_sha = subjects.dataset_hash(selected)
    subject_slug = _subject_slug(ds.name)
    exp.config = {
        "kind": REMOTE_MODE,
        "subject": subject_slug,
        "generation": params.model_dump(),
        "vary_seed_per_repeat": bool(data.get("vary_seed_per_repeat", False)),
        "timeout_s": float(data.get("timeout_s") or settings.default_request_timeout_s),
        "external_consent": False,
        "external_processing": None,
        "blind": bool(data.get("blind", False)),
        "judge": None,
        "system_prompt": system_prompt,
        "dataset": {
            "id": ds.id, "name": ds.name, "version_id": v.id, "version": v.version,
            "subject": subject_slug, "task_type": task_type, "schema": dict(v.schema_json or {}),
            "source": {"format": (v.source or {}).get("format"), "sha256": (v.source or {}).get("sha256")},
            "split_counts": dict((v.stats or {}).get("splits") or {}),
            "record_count": v.record_count, "selected_records": len(selected),
            "selected_record_ids": [r.id for r in selected], "dataset_sha256": dataset_sha,
        },
        "evaluation": eval_cfg,
        "created_at": utcnow().isoformat(),
        "remote": {"provider": "kaggle", "imports": {}},
    }
    for i, entry in enumerate(models, 1):
        m = _remote_model(session, entry)
        exp.models.append(ExperimentModel(
            model_id=m.id, blind_label=f"Candidate-{i}", params=params.model_dump(),
            status="awaiting_remote",
            model_snapshot={
                "id": m.id, "name": entry["name"], "version": entry["revision"], "runtime": REMOTE_RUNTIME,
                "quantization": entry["quantization"], "architecture": None,
                "parameter_count": entry["parameter_count"], "file_format": "transformers",
                "remote_model_name": entry["repo_id"], "provider_config_id": None,
                "size_bytes": None, "sha256": [], "is_dry_run": False,
                "remote_key": entry["key"], "repo_id": entry["repo_id"], "revision": entry["revision"],
            },
        ))
    session.add(exp)
    session.flush()
    bundle_id = new_id("rb_")
    manifest, questions = _bundle_lines(exp, selected, models, bundle_id)
    body = "\n".join([_json_line(manifest), *(_json_line(q) for q in questions)]) + "\n"
    content = body.encode("utf-8")
    path = run_root() / exp.id / "bundle.jsonl"
    _write_atomic(path, content)
    exp.config = {
        **exp.config,
        "bundle": {
            "id": bundle_id, "filename": f"{exp.id}/bundle.jsonl", "sha256": _sha256(content),
            "question_count": len(selected), "dataset_sha256": dataset_sha,
            "models": [e["key"] for e in models], "created_at": utcnow().isoformat(),
            "subject": subject_slug, "dataset_name": ds.name, "dataset_version": v.version,
            "dataset_version_id": v.id, "timeout_s": exp.config["timeout_s"],
        },
    }
    audit(session, "remote_bundle.create", "experiment", exp.id, bundle_id=bundle_id,
          questions=len(selected), models=keys, dataset_version_id=v.id)
    return exp


def _bundle_lines(exp: Experiment, selected: list[DatasetRecord],
                  models: list[dict[str, Any]], bundle_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ds_cfg = exp.config["dataset"]
    manifest = {
        "type": "manifest",
        "schema_version": BUNDLE_SCHEMA,
        "bundle_id": bundle_id,
        "experiment_id": exp.id,
        "workspace_id": exp.workspace_id,
        "created_at": exp.config["created_at"],
        "subject": ds_cfg.get("subject"),
        "timeout_s": exp.config.get("timeout_s"),
        "dataset": {
            "id": ds_cfg["id"], "name": ds_cfg["name"], "version_id": ds_cfg["version_id"],
            "version": ds_cfg["version"], "subject": ds_cfg.get("subject"),
            "task_type": ds_cfg["task_type"],
            "sha256": ds_cfg["dataset_sha256"], "record_count": ds_cfg["record_count"],
            "selected_records": ds_cfg["selected_records"], "schema": ds_cfg["schema"],
            "source": ds_cfg["source"],
        },
        "split": exp.split, "repeats": exp.repeats,
        "generation": exp.config["generation"],
        "vary_seed_per_repeat": exp.config["vary_seed_per_repeat"],
        "evaluation": exp.config["evaluation"],
        "system_prompt": exp.config["system_prompt"],
        "models": [{k: e[k] for k in ("key", "name", "repo_id", "revision", "parameter_count",
                                      "quantization", "licence", "context_length", "gated")} for e in models],
        "question_count": len(selected),
        "approval": {"required": subjects.APPROVED, "approved_records": len(selected),
                     "all_approved": True},
        "notices": [
            "Contains benchmark questions and reference answers. Upload only to a private location.",
            "Do not add learner names, identifiers or other confidential data to this file.",
            "Results are only accepted from real inference; mock or edited outputs are rejected.",
        ],
    }
    questions = []
    private_review_keys = {"review_note", "reviewer", "reviewed_at"}
    for r in selected:
        msgs = _build_messages(exp, r)
        prompt = _prompt_text(msgs)
        metadata = {k: v for k, v in (r.metadata_json or {}).items() if k not in private_review_keys}
        questions.append({
            "type": "question",
            "record_id": r.id, "external_id": r.external_id, "split": r.split,
            "input": r.input, "reference": r.reference, "metadata": metadata,
            "messages": msgs, "prompt": prompt, "prompt_sha256": _sha256(prompt.encode("utf-8")),
        })
    return manifest, questions


def get_run_bundle(exp: Experiment) -> bytes:
    if exp.mode != REMOTE_MODE:
        raise RemoteBenchError("This experiment is not a remote cloud run")
    path = bundle_path(exp)
    if not path.is_file():
        raise RemoteBenchError("The remote bundle file is missing from the data directory")
    content = path.read_bytes()
    expected = str(((exp.config or {}).get("bundle") or {}).get("sha256") or "")
    if _sha256(content) != expected:
        raise RemoteBenchError("The stored bundle no longer matches its recorded checksum")
    return content


def _parse_jsonl(text: str) -> list[dict[str, Any]]:
    if len(text) > MAX_RESULTS_CHARS:
        raise RemoteBenchError(f"Result file is too large (limit {MAX_RESULTS_CHARS // 1_000_000} MB)")
    rows: list[dict[str, Any]] = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as e:
            raise RemoteBenchError(f"Line {n} is not valid JSON: {e.msg}") from e
        if not isinstance(obj, dict):
            raise RemoteBenchError(f"Line {n} must be a JSON object")
        rows.append(obj)
    if not rows:
        raise RemoteBenchError("The result file is empty")
    return rows


def _require_sha(value: Any, label: str) -> str:
    sha = str(value or "").strip().lower()
    if len(sha) != 64 or any(ch not in "0123456789abcdef" for ch in sha):
        raise RemoteBenchError(f"{label} must be a 64-character SHA-256 digest")
    return sha


def _optional_number(value: Any, label: str) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RemoteBenchError(f"{label} must be a number")
    v = float(value)
    if v < 0 or v != v or v == float("inf"):
        raise RemoteBenchError(f"{label} must be a finite non-negative number")
    return v


def _optional_int(value: Any, label: str) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise RemoteBenchError(f"{label} must be an integer")
    try:
        v = int(value)
    except (TypeError, ValueError) as e:
        raise RemoteBenchError(f"{label} must be an integer") from e
    if v < 0:
        raise RemoteBenchError(f"{label} must be non-negative")
    return v


def _timestamp(value: Any, label: str) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as e:
        raise RemoteBenchError(f"{label} is not an ISO-8601 timestamp") from e
    if d.tzinfo is not None:
        d = d.astimezone(timezone.utc).replace(tzinfo=None)
    return d


def import_results(session: Session, exp: Experiment, text: str) -> dict[str, Any]:
    if exp.mode != REMOTE_MODE:
        raise RemoteBenchError("This experiment is not a remote cloud run")
    content = get_run_bundle(exp)
    bundle_manifest, questions = _bundle(content)
    rows = _parse_jsonl(text)
    manifests = [r for r in rows if r.get("type") == "runtime_manifest"]
    responses = [r for r in rows if r.get("type") == "response"]
    if len(manifests) != 1:
        raise RemoteBenchError("The result file must contain exactly one runtime_manifest line")
    if not responses:
        raise RemoteBenchError("The result file contains no responses")
    man = manifests[0]
    if man.get("schema_version") != RESULTS_SCHEMA:
        raise RemoteBenchError(f"Unsupported result schema; expected {RESULTS_SCHEMA}")
    if str(man.get("experiment_id")) != exp.id:
        raise RemoteBenchError("The result file belongs to a different experiment")
    if str(man.get("bundle_id")) != str(exp.config["bundle"]["id"]):
        raise RemoteBenchError("The result file was produced from a different bundle")
    if _require_sha(man.get("bundle_sha256"), "bundle_sha256") != exp.config["bundle"]["sha256"]:
        raise RemoteBenchError("The bundle checksum does not match this experiment")
    ds_sha = str(man.get("dataset_sha256") or "").lower()
    if ds_sha != exp.config["dataset"]["dataset_sha256"]:
        raise RemoteBenchError("The dataset checksum does not match this experiment")
    if str(man.get("dataset_version_id")) != exp.dataset_version_id:
        raise RemoteBenchError("The result file was produced for a different dataset version")
    if man.get("real_inference") is not True:
        raise RemoteBenchError("Results must come from real model inference, not a mock run")
    if man.get("generation") != exp.config["generation"]:
        raise RemoteBenchError("The notebook generation settings differ from the prepared bundle")
    key = str(man.get("model_key") or "")
    entry = CATALOG_BY_KEY.get(key)
    if entry is None:
        raise RemoteBenchError("Unknown remote model key in the result manifest")
    if key not in ((exp.config.get("bundle") or {}).get("models") or []):
        raise RemoteBenchError("This model was not selected for this remote run")
    if str(man.get("repo_id")) != entry["repo_id"] or str(man.get("model_revision")) != entry["revision"]:
        raise RemoteBenchError("The result file reports a different repository or revision than the pinned model")
    em = next((m for m in exp.models if (m.model_snapshot or {}).get("remote_key") == key), None)
    if em is None:
        raise RemoteBenchError("The prepared experiment has no slot for this model")
    existing = session.scalar(select(GenericResponse.id).where(GenericResponse.experiment_model_id == em.id))
    if em.status == "imported" or existing is not None:
        raise RemoteBenchError("Results for this model were already imported; duplicate imports are refused")

    runtime = man.get("runtime")
    hardware = man.get("hardware")
    if not isinstance(runtime, dict) or not isinstance(hardware, dict):
        raise RemoteBenchError("runtime and hardware objects are required in the result manifest")
    if str(runtime.get("provider") or "").lower() != "kaggle":
        raise RemoteBenchError("This importer accepts results from the Kaggle notebook only")
    if len(json.dumps(man, ensure_ascii=False)) > 100_000:
        raise RemoteBenchError("The result manifest is unexpectedly large")

    expected = {r["record_id"]: r for r in questions}
    seen: set[tuple[str, int]] = set()
    parsed: list[dict[str, Any]] = []
    for i, r in enumerate(responses, 1):
        rid = str(r.get("record_id") or "")
        if rid not in expected:
            raise RemoteBenchError(f"Response {i} refers to a record that is not in this bundle")
        if r.get("model_key") not in (None, "", key):
            raise RemoteBenchError(f"Response {i} reports a different model key")
        try:
            repeat = int(r.get("repeat_index"))
        except (TypeError, ValueError) as e:
            raise RemoteBenchError(f"Response {i} has an invalid repeat_index") from e
        if repeat < 0 or repeat >= exp.repeats:
            raise RemoteBenchError(f"Response {i} has repeat_index outside 0..{exp.repeats - 1}")
        pair = (rid, repeat)
        if pair in seen:
            raise RemoteBenchError(f"Response {i} duplicates record {rid} repeat {repeat}")
        seen.add(pair)
        status = str(r.get("status") or "")
        if status not in ("ok", "empty", "timeout", "runtime_failure"):
            raise RemoteBenchError(f"Response {i} has an unsupported status '{status}'")
        response_text = r.get("response_text")
        if response_text is not None and not isinstance(response_text, str):
            raise RemoteBenchError(f"Response {i} response_text must be a string")
        if status == "ok" and not str(response_text or "").strip():
            raise RemoteBenchError(f"Response {i} is marked ok but has no text")
        if response_text and len(response_text) > 1_000_000:
            raise RemoteBenchError(f"Response {i} exceeds the 1,000,000 character limit")
        psha = _require_sha(r.get("prompt_sha256"), f"response {i} prompt_sha256")
        if psha != expected[rid]["prompt_sha256"]:
            raise RemoteBenchError(f"Response {i} does not match the prepared prompt")
        parsed.append({
            "record_id": rid, "repeat_index": repeat, "status": status,
            "response_text": response_text, "error": str(r.get("error") or "")[:2000] or None,
            "ttft_ms": _optional_number(r.get("ttft_ms"), f"response {i} ttft_ms"),
            "latency_ms": _optional_number(r.get("latency_ms"), f"response {i} latency_ms"),
            "input_tokens": _optional_int(r.get("input_tokens"), f"response {i} input_tokens"),
            "completion_tokens": _optional_int(r.get("completion_tokens"), f"response {i} completion_tokens"),
            "tokens_per_s": _optional_number(r.get("tokens_per_s"), f"response {i} tokens_per_s"),
            "system_ram_mb": _optional_number(r.get("system_ram_mb"), f"response {i} system_ram_mb"),
            "peak_gpu_mem_mb": _optional_number(r.get("peak_gpu_mem_mb"), f"response {i} peak_gpu_mem_mb"),
            "started_at": _timestamp(r.get("started_at"), f"response {i} started_at"),
            "finished_at": _timestamp(r.get("finished_at"), f"response {i} finished_at"),
        })
    want = {(rid, repeat) for rid in expected for repeat in range(exp.repeats)}
    missing = want - seen
    if missing:
        rid, repeat = sorted(missing)[0]
        raise RemoteBenchError(
            f"Results are incomplete: {len(missing)} of {len(want)} expected responses are missing "
            f"(for example record {expected[rid]['external_id'] or rid}, repeat {repeat}). "
            "Resume the notebook; partial model files are not imported.")
    if len(seen) != len(want):
        raise RemoteBenchError("The result file contains an unexpected number of responses")

    # Rebuild prompts from the frozen dataset and ensure they still equal the bundle.
    records = {r.id: r for r in session.scalars(select(DatasetRecord).where(
        DatasetRecord.version_id == exp.dataset_version_id))}
    selected_ids = list(exp.config["dataset"].get("selected_record_ids") or [])
    selected_db = [records[rid] for rid in selected_ids if rid in records]
    if len(selected_db) != len(selected_ids) or set(expected) != set(selected_ids):
        raise RemoteBenchError("The experiment's selected records no longer match the bundle")
    if subjects.dataset_hash(_order(selected_db)) != exp.config["dataset"]["dataset_sha256"]:
        raise RemoteBenchError("The frozen dataset no longer matches the dataset checksum in the bundle")
    for rid, q in expected.items():
        rec = records.get(rid)
        if rec is None:
            raise RemoteBenchError("A bundle record is missing from the dataset version")
        if _prompt_sha(_build_messages(exp, rec)) != q["prompt_sha256"]:
            raise RemoteBenchError("The dataset no longer produces the prompts recorded in the bundle")

    cloud = {
        "provider": "kaggle",
        "runtime": exporting.safe_config(runtime),
        "hardware": exporting.safe_config(hardware),
        "model_key": key, "repo_id": entry["repo_id"], "revision": entry["revision"],
        "quantization": entry["quantization"],
    }
    em.runtime_info = {**(em.runtime_info or {}), "remote_cloud": cloud,
                       "imported_at": utcnow().isoformat()}
    load_ms = _optional_number(runtime.get("load_time_ms"), "runtime.load_time_ms")
    if load_ms is not None:
        em.load_time_ms = load_ms
        session.add(HardwareMeasurement(experiment_model_id=em.id, metric="load_time",
                                        value=load_ms, unit="ms", note="Remote model load time"))
    gpu_total = _optional_number(hardware.get("gpu_memory_mb"), "hardware.gpu_memory_mb")
    peak_gpu = _optional_number(hardware.get("peak_gpu_memory_mb"), "hardware.peak_gpu_memory_mb")
    sys_peak = _optional_number(hardware.get("system_ram_peak_mb"), "hardware.system_ram_peak_mb")
    for metric, value, unit, note in (
        ("gpu_memory_total", gpu_total, "MB", "Cloud GPU memory capacity"),
        ("peak_gpu_mem", peak_gpu, "MB", "Peak GPU memory allocated during remote inference"),
        ("system_ram_peak", sys_peak, "MB", "Peak system RAM observed by the remote notebook"),
    ):
        if value is not None:
            session.add(HardwareMeasurement(experiment_model_id=em.id, metric=metric, value=value,
                                            unit=unit, note=note))
    gen = exp.config["generation"]
    runtime_failures = 0
    evaluation_failures = 0
    for item in parsed:
        rec = records[item["record_id"]]
        seed = gen.get("seed")
        if exp.config.get("vary_seed_per_repeat") and seed is not None:
            seed = int(seed) + item["repeat_index"]
        resp = GenericResponse(
            experiment_id=exp.id, experiment_model_id=em.id, dataset_record_id=rec.id,
            repeat_index=item["repeat_index"], prompt=_prompt_text(_build_messages(exp, rec)),
            response_text=item["response_text"], status=item["status"], error=item["error"],
            ttft_ms=item["ttft_ms"], latency_ms=item["latency_ms"],
            input_tokens=item["input_tokens"],
            completion_tokens=item["completion_tokens"], tokens_per_s=item["tokens_per_s"],
            peak_rss_mb=item["system_ram_mb"], seed=seed,
            started_at=item["started_at"], finished_at=item["finished_at"],
            inference_provider=f"remote_{cloud['provider']}"[:40], n_ctx=gen.get("n_ctx"),
            generation_settings=gen, real_inference=(item["status"] == "ok"),
            review_status="pending",
        )
        session.add(resp)
        session.flush()
        try:
            ev = _evaluate(session, resp, exp, rec, {}, session.get(LLMModel, em.model_id))
        except Exception as e:  # an evaluator bug must not lose an imported response
            log.exception("remote import evaluation failed")
            from ..orm import GenericEvaluation

            ev = GenericEvaluation(response_id=resp.id, role="primary", method="none",
                                   evaluator="import-v1", evaluator_version="1",
                                   outcome="evaluation_failure", explanation=f"{type(e).__name__}: {e}",
                                   needs_human_review=True)
            session.add(ev)
        if item["status"] in ("timeout", "runtime_failure"):
            runtime_failures += 1
        if ev.outcome == "evaluation_failure":
            evaluation_failures += 1
    em.status = "imported"
    em.error = None
    imported_at = utcnow()
    exp.config = {
        **exp.config,
        "remote": {
            **exp.config["remote"],
            "imports": {
                **exp.config["remote"].get("imports", {}),
                key: {
                    "imported_at": imported_at.isoformat(),
                    "sha256": _sha256(text.encode("utf-8")),
                    "responses": len(parsed),
                    "runtime_failures": runtime_failures,
                    "evaluation_failures": evaluation_failures,
                    "model_revision": entry["revision"],
                    "hardware": exporting.safe_config(hardware),
                    "runtime": exporting.safe_config(runtime),
                },
            },
        },
    }
    exp.started_at = exp.started_at or _timestamp(man.get("started_at"), "started_at") or utcnow()
    all_imported = all(m.status == "imported" for m in exp.models)
    total_runtime = sum(int(v.get("runtime_failures") or 0) for v in exp.config["remote"]["imports"].values())
    total_eval = sum(int(v.get("evaluation_failures") or 0) for v in exp.config["remote"]["imports"].values())
    exp.config = {**exp.config, "runtime_failures": total_runtime, "evaluation_failures": total_eval}
    if all_imported:
        exp.status = "completed" if total_runtime == 0 else "completed_with_failures"
        exp.finished_at = utcnow()
    else:
        exp.status = "partial"
    audit(session, "remote_results.import", "experiment", exp.id, model=key,
          responses=len(parsed), sha256=exp.config["remote"]["imports"][key]["sha256"])
    return {
        "experiment_id": exp.id, "model_key": key, "model": entry["name"],
        "imported_responses": len(parsed), "runtime_failures": runtime_failures,
        "evaluation_failures": evaluation_failures, "status": exp.status,
        "models_imported": sum(1 for m in exp.models if m.status == "imported"),
        "models_total": len(exp.models),
        "note": "Educational scores are computed locally on the imported text; cloud performance "
                "metrics are recorded separately and are not part of academic accuracy.",
    }


def _bundle(content: bytes) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows = _parse_jsonl(content.decode("utf-8"))
    manifests = [r for r in rows if r.get("type") == "manifest"]
    questions = [r for r in rows if r.get("type") == "question"]
    if len(manifests) != 1:
        raise RemoteBenchError("The stored bundle has no unique manifest")
    if manifests[0].get("schema_version") != BUNDLE_SCHEMA:
        raise RemoteBenchError("The stored bundle has an unsupported schema")
    if not questions:
        raise RemoteBenchError("The stored bundle has no questions")
    return manifests[0], questions


def list_runs(session: Session, ws_id: str) -> list[dict[str, Any]]:
    out = []
    for exp in session.scalars(select(Experiment).where(Experiment.mode == REMOTE_MODE)
                               .order_by(Experiment.created_at.desc())):
        if exp.workspace_id != ws_id:
            continue
        cfg = exp.config or {}
        ds_cfg = cfg.get("dataset") or {}
        subject = cfg.get("subject") or _subject_slug(ds_cfg.get("name"))
        imports = (cfg.get("remote") or {}).get("imports") or {}
        models = []
        for m in exp.models:
            snap = m.model_snapshot or {}
            key = snap.get("remote_key")
            imported = imports.get(key)
            if m.status != "imported":
                state = "pending"
            elif int((imported or {}).get("runtime_failures") or 0) > 0:
                state = "failed"
            else:
                state = "completed"
            models.append({
                "key": key, "name": snap.get("name"),
                "repo_id": snap.get("repo_id"), "revision": snap.get("revision"),
                "status": m.status, "state": state, "imported": imported,
            })
        counts = {
            "total": len(models),
            "completed": sum(1 for m in models if m["state"] == "completed"),
            "failed": sum(1 for m in models if m["state"] == "failed"),
            "pending": sum(1 for m in models if m["state"] == "pending"),
        }
        out.append({
            "id": exp.id, "name": exp.name, "status": exp.status, "split": exp.split,
            "repeats": exp.repeats, "created_at": exp.created_at.isoformat(),
            "finished_at": exp.finished_at.isoformat() if exp.finished_at else None,
            "dataset_version_id": exp.dataset_version_id,
            "subject": subject,
            "subject_name": subjects.subject_name(subject) if subject else None,
            "dataset": {
                "name": ds_cfg.get("name"), "version": ds_cfg.get("version"),
                "version_id": ds_cfg.get("version_id"), "task_type": ds_cfg.get("task_type"),
                "sha256": ds_cfg.get("dataset_sha256"),
            },
            "timeout_s": cfg.get("timeout_s"),
            "bundle": cfg.get("bundle"),
            "models": models,
            "model_counts": counts,
        })
    return out
