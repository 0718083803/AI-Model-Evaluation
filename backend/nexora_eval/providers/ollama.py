"""Ollama adapter (local daemon). Uses Ollama's own timing counters, which are precise."""
from __future__ import annotations

import json
import threading
import time
from typing import Any

import httpx

from ..config import GenerationDefaults
from .base import ChatProvider, GenerationResult, Message, ProviderCancelled, ProviderError, ProviderTimeout


class OllamaProvider(ChatProvider):
    capabilities = {"streaming": True, "cancellation": True, "json_mode": True, "token_counts": True, "seed": True}
    kind = "ollama"
    is_external = False

    def __init__(self, label: str, base_url: str, model: str) -> None:
        super().__init__(label)
        self.base_url = base_url.rstrip("/")
        self.model = model

    def chat(self, messages: list[Message], params: GenerationDefaults, timeout_s: float = 300.0, *,
             cancel: "threading.Event | None" = None, json_mode: bool = False) -> GenerationResult:
        opts: dict[str, Any] = {
            "temperature": params.temperature, "top_p": params.top_p, "num_predict": params.max_tokens,
            "num_ctx": params.n_ctx, "repeat_penalty": params.repeat_penalty,
        }
        if params.top_k is not None:
            opts["top_k"] = params.top_k
        if params.seed is not None:
            opts["seed"] = params.seed
        if params.threads:
            opts["num_thread"] = params.threads
        if params.batch_size:
            opts["num_batch"] = params.batch_size
        opts["num_gpu"] = params.n_gpu_layers
        body = {"model": self.model, "messages": messages, "stream": True, "options": opts}
        if json_mode:
            body["format"] = "json"
        t0 = time.perf_counter()
        ttft = None
        parts: list[str] = []
        final: dict[str, Any] = {}
        try:
            with httpx.Client(timeout=httpx.Timeout(timeout_s, connect=10)) as c:
                with c.stream("POST", f"{self.base_url}/api/chat", json=body) as r:
                    if r.status_code >= 400:
                        raise ProviderError(f"HTTP {r.status_code}: {r.read().decode('utf-8', 'replace')[:300]}")
                    for line in r.iter_lines():
                        if cancel is not None and cancel.is_set():
                            raise ProviderCancelled("cancelled during generation")
                        if not line:
                            continue
                        ev = json.loads(line)
                        if ev.get("error"):
                            raise ProviderError(ev["error"])
                        piece = (ev.get("message") or {}).get("content")
                        if piece:
                            if ttft is None:
                                ttft = (time.perf_counter() - t0) * 1000
                            parts.append(piece)
                        if ev.get("done"):
                            final = ev
        except httpx.TimeoutException as e:
            raise ProviderTimeout(f"Timed out after {timeout_s}s") from e
        except httpx.HTTPError as e:
            raise ProviderError(f"connection error: {e}") from e
        latency = (time.perf_counter() - t0) * 1000
        ec, ed = final.get("eval_count"), final.get("eval_duration")
        return GenerationResult(
            text="".join(parts), ttft_ms=ttft, latency_ms=latency, completion_tokens=ec,
            prompt_tokens=final.get("prompt_eval_count"),
            tokens_per_s=(ec / (ed / 1e9)) if ec and ed else None,
            token_count_method="reported" if ec else "unavailable",
            finish_reason=final.get("done_reason"),
            raw={"load_duration_ms": (final.get("load_duration") or 0) / 1e6},
        )

    def health(self) -> dict[str, Any]:
        try:
            r = httpx.get(f"{self.base_url}/api/tags", timeout=5)
            return {"ok": r.status_code == 200, "models": [m["name"] for m in r.json().get("models", [])]}
        except Exception as e:
            return {"ok": False, "error": str(e)}


def list_ollama_models(base_url: str) -> list[dict[str, Any]]:
    r = httpx.get(f"{base_url.rstrip('/')}/api/tags", timeout=5)
    r.raise_for_status()
    return r.json().get("models", [])
