"""Build providers from stored configuration and enforce external-transmission policy."""
from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.orm import Session

from ..config import get_settings
from ..orm import ProviderConfig
from ..secrets import get_secret
from .anthropic_api import AnthropicProvider
from .base import ChatProvider, ProviderError
from .mock import MockProvider
from .ollama import OllamaProvider
from .openai_compat import OpenAICompatProvider

ROLE_SETTING = {
    "generator": "generator_provider_id",
    "reference": "reference_provider_id",
    "judge": "judge_provider_id",
    "second_judge": "second_judge_provider_id",
}


class ExternalTransmissionBlocked(ProviderError):
    pass


def build_provider(cfg: ProviderConfig) -> ChatProvider:
    if cfg.kind == "openai_compat":
        if not cfg.base_url or not cfg.model_name:
            raise ProviderError("Provider needs base_url and model_name")
        p: ChatProvider = OpenAICompatProvider(
            cfg.name, cfg.base_url, cfg.model_name, api_key=get_secret(cfg.api_key_ref),
            is_external=cfg.is_external, send_llamacpp_extras=bool(cfg.extra.get("llamacpp_extras")),
            max_retries=cfg.max_retries,
        )
    elif cfg.kind == "anthropic":
        p = AnthropicProvider(cfg.name, cfg.model_name, get_secret(cfg.api_key_ref),
                              effort=str(cfg.extra.get("effort") or "medium"), max_retries=cfg.max_retries)
    elif cfg.kind == "ollama":
        p = OllamaProvider(cfg.name, cfg.base_url or get_settings().ollama_url, cfg.model_name or "")
    elif cfg.kind == "mock":
        p = MockProvider(cfg.name)
    else:
        raise ProviderError(f"Unsupported provider kind for AI service: {cfg.kind}")
    return p


def provider_for_role(session: Session, role: str, override_id: str | None = None) -> tuple[ProviderConfig, ChatProvider] | None:
    pid = override_id or getattr(get_settings(), ROLE_SETTING[role])
    if not pid:
        return None
    cfg = session.get(ProviderConfig, pid)
    if not cfg:
        return None
    return cfg, build_provider(cfg)


def external_processing_snapshot(session: Session, models: list[Any], providers: list[tuple[str, Any]],
                                 data_description: str) -> dict[str, Any] | None:
    """Describe every external party a run would contact, or None when everything stays local.

    Used to require per-run consent and to record exactly which provider received which data.
    Unknown provider configurations for remote models are treated as external (fail closed)."""
    entries: list[dict[str, Any]] = []
    for m in models:
        if m is None:
            continue
        cfg = session.get(ProviderConfig, m.provider_config_id) if \
            m.runtime == "openai_compat" and m.provider_config_id else None
        if cfg is None and m.runtime == "openai_compat":
            entries.append({"role": "model", "model_id": m.id, "model": m.name,
                            "provider": None, "base_url": None, "remote_model_name": m.remote_model_name})
            continue
        if cfg is not None and cfg.is_external:
            entries.append({"role": "model", "model_id": m.id, "model": m.name, "provider": cfg.name,
                            "kind": cfg.kind, "base_url": cfg.base_url, "remote_model_name": m.remote_model_name})
    for role, cfg in providers:
        if cfg is not None and cfg.is_external:
            entries.append({"role": role, "provider": cfg.name, "kind": cfg.kind, "base_url": cfg.base_url,
                            "remote_model_name": cfg.model_name})
    if not entries:
        return None
    return {"data": data_description, "providers": entries}


def describe_external(external: dict[str, Any]) -> str:
    parts = []
    for p in external["providers"]:
        who = p.get("model") or p.get("provider") or "unknown provider"
        where = p.get("base_url") or "external service"
        parts.append(f"{who} via {where}")
    return "; ".join(parts)


def ensure_external_allowed(cfg: ProviderConfig, documents_permitted: list[bool | None]) -> None:
    """Raise unless sending to this provider is allowed.

    * Local providers (is_external=False) are always allowed.
    * External providers require the global 'external AI' switch AND every source
      document involved to have external_processing_permitted == True.
    """
    if not cfg.is_external:
        return
    if not get_settings().external_ai_enabled:
        raise ExternalTransmissionBlocked(
            "External AI processing is disabled in Settings. Enable it explicitly, or configure a local provider."
        )
    if any(p is not True for p in documents_permitted):
        raise ExternalTransmissionBlocked(
            "At least one source document has not been marked as permitted for external AI processing. "
            "Update its permission record in the Document Library, or use a local provider."
        )


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> Any:
    """Parse the first JSON object/array in model output; raises ValueError if none is valid."""
    if text is None:
        raise ValueError("empty output")
    candidates = [m.group(1) for m in _FENCE.finditer(text)] + [text]
    for cand in candidates:
        cand = cand.strip()
        try:
            return json.loads(cand)
        except json.JSONDecodeError:
            pass
        for opener, closer in (("{", "}"), ("[", "]")):
            start = cand.find(opener)
            while start != -1:
                depth, in_str, esc = 0, False, False
                for i in range(start, len(cand)):
                    ch = cand[i]
                    if in_str:
                        if esc:
                            esc = False
                        elif ch == "\\":
                            esc = True
                        elif ch == '"':
                            in_str = False
                        continue
                    if ch == '"':
                        in_str = True
                    elif ch == opener:
                        depth += 1
                    elif ch == closer:
                        depth -= 1
                        if depth == 0:
                            try:
                                return json.loads(cand[start : i + 1])
                            except json.JSONDecodeError:
                                break
                start = cand.find(opener, start + 1)
    raise ValueError("no valid JSON object found in output")
