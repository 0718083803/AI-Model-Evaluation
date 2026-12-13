"""Pluggable deterministic and model-based evaluators for universal datasets.

Every evaluator records what it measured. Missing references, invalid outputs and provider
failures produce ``skipped``/``evaluation_failure`` with no score; they are never silently
converted into zero. Token-overlap scoring is explicitly labelled as a lexical metric, not a
semantic judgement.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from ..config import GenerationDefaults
from ..evaluation import graders, judge as judge_mod
from ..providers.base import ChatProvider, ProviderError
from ..providers.registry import extract_json

TOKEN_RE = re.compile(r"[a-z0-9]+")
FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S | re.I)
LABEL_SEP = re.compile(r"[\s,.;:()\[\]{}\"'`]+")


@dataclass
class Verdict:
    ok: bool
    method: str
    outcome: str
    score: float | None = None
    max_score: float | None = None
    explanation: str = ""
    confidence: float | None = None
    needs_human_review: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


def normalize(text: str) -> str:
    return " ".join(str(text or "").strip().lower().split())


def normalize_answer(text: str) -> str:
    """Punctuation-insensitive lexical normalisation for normalised matching.

    This remains deterministic and is not semantic equivalence: punctuation is treated as a
    separator, while extra or substituted words still make the answer different.
    """
    folded = unicodedata.normalize("NFKC", str(text or "")).casefold()
    separated = re.sub(r"[^\w\s]", " ", folded, flags=re.UNICODE)
    return " ".join(separated.split())


def tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(str(text or "").lower())


def extract_prompt(record: Any, schema: dict[str, Any]) -> str:
    inp = dict(record.input or {})
    ev = schema.get("evaluation") or {}
    field_cfg = (schema.get("fields") or {}).get("input") or {}
    preferred = next((k for k in ("prompt", "question", "instruction", "text", "input") if inp.get(k) not in (None, "")), None)
    if preferred:
        prompt = str(inp[preferred])
    elif len(inp) == 1:
        prompt = str(next(iter(inp.values())))
    else:
        prompt = json.dumps(inp, ensure_ascii=False, indent=2)
    task = schema.get("task_type")
    if task == "classification":
        labels = ev.get("labels") or (schema.get("labels") or [])
        if labels:
            prompt += "\n\nChoose exactly one label from: " + ", ".join(str(x) for x in labels)
    if task == "structured_output" and ev.get("schema"):
        prompt += "\n\nReturn JSON matching this schema:\n" + json.dumps(ev["schema"], ensure_ascii=False)
    instruction = (schema.get("instruction") or "").strip()
    if instruction and normalize(instruction) not in normalize(prompt):
        prompt = f"{instruction}\n\n{prompt}"
    # The field map currently uses declared roles; keep the name for future per-field instructions.
    _ = field_cfg
    return prompt


def system_instruction(schema: dict[str, Any]) -> str:
    task = schema.get("task_type")
    base = (schema.get("system_prompt") or "You are a helpful, accurate assistant.").strip()
    extra = {
        "classification": "Answer with only the class label, no explanation.",
        "structured_output": "Return only valid JSON with no markdown fences or commentary.",
        "translation": "Translate faithfully. Do not add commentary.",
        "summarisation": "Summarise accurately without inventing facts.",
        "code_generation": "Provide correct, runnable code and no unsupported claims.",
        "qa": "If you are unsure, say so rather than inventing an answer.",
    }.get(task)
    return f"{base}\n{extra}" if extra else base


def _reference_text(record: Any) -> str:
    ref = dict(record.reference or {})
    for key in ("answer", "reference", "target", "expected", "output", "translation", "summary"):
        if ref.get(key) not in (None, ""):
            return str(ref[key])
    if len(ref) == 1:
        return str(next(iter(ref.values())))
    return ""


def _reference_label(record: Any) -> str | None:
    ref = dict(record.reference or {})
    for key in ("label", "class", "category", "target"):
        if ref.get(key) not in (None, ""):
            return str(ref[key]).strip()
    return None


def resolved_method(schema: dict[str, Any], record: Any) -> str:
    ev = schema.get("evaluation") or {}
    method = ev.get("method") or "auto"
    task = schema.get("task_type")
    if method == "auto":
        if task == "classification":
            return "classification"
        if task == "structured_output":
            return "json_schema"
        if task == "qa":
            return "normalized_match"
        if task in ("text_generation", "translation", "summarisation"):
            return "judge"
        return "none"
    return method


def _max_score(ev: dict[str, Any]) -> float:
    try:
        return max(1e-9, float(ev.get("max_score", 1.0)))
    except (TypeError, ValueError):
        return 1.0


def _simple_schema_errors(value: Any, schema: dict[str, Any]) -> list[str]:
    """Small JSON-schema subset: required, type, properties, items, enum, min/max."""
    errors: list[str] = []
    if not isinstance(schema, dict):
        return errors
    t = schema.get("type")
    if t:
        ok = {
            "object": isinstance(value, dict), "array": isinstance(value, list), "string": isinstance(value, str),
            "number": isinstance(value, (int, float)) and not isinstance(value, bool),
            "integer": isinstance(value, int) and not isinstance(value, bool), "boolean": isinstance(value, bool),
            "null": value is None,
        }.get(t)
        if ok is False:
            errors.append(f"expected {t}")
            return errors
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"value is not one of {schema['enum']}")
    if isinstance(value, dict):
        for key in schema.get("required", []) or []:
            if key not in value:
                errors.append(f"missing required property '{key}'")
        for key, sub in (schema.get("properties") or {}).items():
            if key in value:
                errors.extend(f"{key}: {e}" for e in _simple_schema_errors(value[key], sub))
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, item in enumerate(value):
            errors.extend(f"[{i}]: {e}" for e in _simple_schema_errors(item, schema["items"]))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"above maximum {schema['maximum']}")
    return errors


def _parse_json(text: str) -> tuple[Any, str | None]:
    raw = str(text or "").strip()
    m = FENCE_RE.fullmatch(raw) or FENCE_RE.search(raw)
    if m:
        raw = m.group(1).strip()
    try:
        return json.loads(raw), None
    except json.JSONDecodeError as e:
        return None, str(e)


def extract_label(text: str, labels: list[str] | None = None) -> str:
    norm = normalize(text)
    if labels:
        known = {normalize(x): str(x) for x in labels}
        if norm in known:
            return known[norm]
        hits = [v for k, v in known.items() if k and (norm.startswith(k + " ") or norm == k or
                                                        re.search(rf"(?<!\w){re.escape(k)}(?!\w)", norm))]
        if len(hits) == 1:
            return hits[0]
    first = LABEL_SEP.split(str(text or "").strip())[0]
    return first or norm


def evaluate(record: Any, schema: dict[str, Any], text: str, *, status: str = "ok",
             judge_provider: ChatProvider | None = None, judge_identity: dict[str, Any] | None = None,
             judge_independent: bool = True) -> Verdict:
    ev = schema.get("evaluation") or {}
    method = resolved_method(schema, record)
    max_score = _max_score(ev)
    if status in ("timeout", "runtime_failure"):
        return Verdict(False, method, status, None, max_score, f"Generation {status}; not scored", raw={"status": status})
    if status == "empty" or not str(text or "").strip():
        return Verdict(False, method, "unanswered", None, max_score, "Empty response; not scored", raw={"status": "empty"})
    ref = _reference_text(record)
    label = _reference_label(record)
    needs_ref = method in ("exact_match", "normalized_match", "contains", "reference_tokens", "numeric", "judge", "classification")
    # A numeric expectation configured on the evaluator is itself a reference value.
    if method == "numeric" and (ev.get("expected") is not None or ev.get("numeric_answer") is not None):
        needs_ref = False
    if needs_ref and not ref and not label:
        return Verdict(False, method, "skipped", None, max_score,
                       "No reference answer/label: this response cannot be scored deterministically.")
    if method == "none" or method == "human":
        return Verdict(False, "none", "pending_review", None, max_score,
                       "No automatic evaluator selected; awaiting human evaluation.", needs_human_review=True)
    if method == "exact_match":
        ok = str(text).strip() == ref.strip()
        return Verdict(True, method, "correct" if ok else "incorrect", max_score if ok else 0.0, max_score,
                       "Exact text match." if ok else "Text does not exactly match the reference.", confidence=1.0,
                       raw={"reference": ref})
    if method == "normalized_match":
        ok = normalize_answer(text) == normalize_answer(ref)
        return Verdict(True, method, "correct" if ok else "incorrect", max_score if ok else 0.0, max_score,
                       "Normalised text matches the reference (case, punctuation and whitespace ignored)."
                       if ok else "Normalised text differs from the reference (case, punctuation and whitespace ignored).",
                       confidence=0.95, raw={"reference": ref})
    if method == "contains":
        ok = normalize(ref) in normalize(text)
        return Verdict(True, method, "correct" if ok else "incorrect", max_score if ok else 0.0, max_score,
                       "Reference appears in the response." if ok else "Reference does not appear in the response.",
                       confidence=0.8, raw={"reference": ref})
    if method == "reference_tokens":
        a, b = tokens(ref), tokens(text)
        if not a:
            return Verdict(False, method, "skipped", None, max_score, "Reference has no comparable tokens.")
        overlap = sum((Counter(a) & Counter(b)).values())
        precision = overlap / len(b) if b else 0.0
        recall = overlap / len(a)
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        threshold = float(ev.get("min_f1", 0.6))
        outcome = "correct" if f1 >= 0.8 else ("partially_correct" if f1 >= threshold else "incorrect")
        return Verdict(True, method, outcome, round(f1 * max_score, 4), max_score,
                       f"Lexical token F1 {f1:.2f} (threshold {threshold:.2f}); this is not a semantic judgement.",
                       confidence=0.6, needs_human_review=outcome == "partially_correct",
                       raw={"precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3),
                            "threshold": threshold, "metric": "token_f1"})
    if method == "numeric":
        expected_raw = ev.get("expected", ev.get("numeric_answer"))
        if expected_raw is None:
            expected_raw = graders.extract_final_number(ref)[0]
        try:
            expected = float(expected_raw)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return Verdict(False, method, "evaluation_failure", None, max_score, "Numeric expected value is not configured.")
        g = graders.grade_numeric(str(text), expected, max_score, ev.get("tolerance"), ev.get("relative_tolerance"),
                                  ev.get("unit"))
        return Verdict(True, method, g.outcome, g.score, max_score, g.explanation, confidence=0.9,
                       needs_human_review=bool(g.parsed.get("less_reliable")) and g.outcome == "incorrect", raw=g.parsed)
    if method == "json_schema":
        parsed, err = _parse_json(str(text))
        if err:
            return Verdict(True, method, "incorrect", 0.0, max_score, f"Response is not valid JSON: {err}",
                           confidence=1.0, raw={"error": err})
        errors = _simple_schema_errors(parsed, ev.get("schema") or {})
        ok = not errors
        return Verdict(True, method, "correct" if ok else "incorrect", max_score if ok else 0.0, max_score,
                       "Valid JSON and schema." if ok else "JSON schema errors: " + "; ".join(errors[:8]),
                       confidence=1.0, raw={"parsed": parsed, "schema_errors": errors})
    if method == "classification":
        expected = (label or ref).strip()
        labels = ev.get("labels") or schema.get("labels") or None
        predicted = extract_label(str(text), labels)
        ok = normalize(predicted) == normalize(expected)
        return Verdict(True, method, "correct" if ok else "incorrect", max_score if ok else 0.0, max_score,
                       f"Predicted '{predicted}'; expected '{expected}'", confidence=1.0,
                       raw={"predicted": predicted, "expected": expected})
    if method == "judge":
        if not judge_independent:
            return Verdict(False, method, "evaluation_failure", None, max_score,
                           "The selected judge is not independent of the model being evaluated; no self-verification is allowed.",
                           needs_human_review=True)
        if judge_provider is None:
            return Verdict(False, method, "pending_review", None, max_score,
                           "Model judge is not configured or external transmission was not permitted.", needs_human_review=True)
        snap = {
            "question_text": extract_prompt(record, schema),
            "marks": max_score,
            "answer": {"text": ref, "alternatives": record.reference.get("alternatives") or []},
            "rubric": {"mode": "all", "criteria": ev.get("rubric") or [
                {"id": "c1", "description": "Answer is factually correct, complete and follows the instruction.", "marks": max_score}]},
        }
        v = judge_mod.judge(judge_provider, snap, str(text), temperature=0.0,
                            max_tokens=int(ev.get("judge_max_tokens", 1200)), timeout_s=float(ev.get("judge_timeout_s", 180)),
                            attempts=2)
        if not v.ok:
            return Verdict(False, method, "evaluation_failure", None, max_score, v.error or "Judge failed",
                           needs_human_review=True, raw={"judge": judge_identity or {}})
        outcome = "correct" if (v.score or 0) >= max_score - 1e-9 else ("incorrect" if (v.score or 0) <= 1e-9 else "partially_correct")
        return Verdict(True, method, outcome, v.score, max_score, v.explanation or "", confidence=v.confidence,
                       needs_human_review=v.needs_human_review or v.uncertain,
                       raw={"judge": judge_identity or {}, "criteria": v.criteria, "factual_errors": v.factual_errors,
                            "missing_points": v.missing_points, "uncertain": v.uncertain,
                            "consistency_issues": v.consistency_issues, "dimensions": v.dimension_scores})
    if method == "code_tests":
        return Verdict(False, method, "skipped", None, max_score,
                       "Sandboxed code execution is not available; the generated code was not executed. "
                       "This is an explicit unsupported capability, not a score of zero.")
    return Verdict(False, method, "evaluation_failure", None, max_score, f"Unknown evaluator '{method}'")


def judge_snapshot_identity(cfg: Any) -> dict[str, Any]:
    if cfg is None:
        return {}
    return {"id": cfg.id, "name": cfg.name, "kind": cfg.kind, "model_name": cfg.model_name, "base_url": cfg.base_url,
            "is_external": cfg.is_external}


def build_judge_provider(cfg: Any) -> ChatProvider:
    from ..providers.registry import build_provider

    return build_provider(cfg)


def judge_generation_defaults() -> GenerationDefaults:
    return GenerationDefaults(temperature=0.0, max_tokens=1200, seed=0)


def provider_error_text(e: Exception) -> str:
    return f"{type(e).__name__}: {e}" if not isinstance(e, ProviderError) else str(e)
