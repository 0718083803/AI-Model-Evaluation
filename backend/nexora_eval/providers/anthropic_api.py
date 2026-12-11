"""Claude (Anthropic API) provider. External and paid: every call sends the prompt to Anthropic.

Uses the official ``anthropic`` SDK. Claude Opus 5.5 always thinks (adaptive); depth is set with
``effort``. Sampling parameters (temperature/top_p/top_k) are not accepted by current Claude models
and are never sent. Cost is computed from the reported token usage and returned in ``raw``.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from ..config import GenerationDefaults
from .base import ChatProvider, GenerationResult, Message, ProviderCancelled, ProviderError, ProviderTimeout

DEFAULT_MODEL = "claude-opus-5-5"

#: USD per 1M tokens (input, output). List prices; cache reads are billed at a lower rate.
PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.00, 40.00),
}
CACHE_READ_FACTOR = 0.05  # cache reads ~$0.20/M on Opus 5.5 = 5% of input price
CACHE_WRITE_FACTOR = 1.25

#: models that accept the server-side refusal fallback parameter
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    p = PRICES.get(model)
    if not p:
        return None
    return round(input_tokens / 1e6 * p[0] + output_tokens / 1e6 * p[1], 6)


def usage_cost(model: str, usage: Any) -> float | None:
    p = PRICES.get(model)
    if not p or usage is None:
        return None
    inp = getattr(usage, "input_tokens", 0) or 0
    out = getattr(usage, "output_tokens", 0) or 0
    cr = getattr(usage, "cache_read_input_tokens", 0) or 0
    cw = getattr(usage, "cache_creation_input_tokens", 0) or 0
    return round((inp + cr * CACHE_READ_FACTOR + cw * CACHE_WRITE_FACTOR) / 1e6 * p[0] + out / 1e6 * p[1], 6)


class AnthropicProvider(ChatProvider):
    kind = "anthropic"
    is_external = True
    capabilities = {"streaming": True, "cancellation": True, "json_mode": False, "token_counts": True, "seed": False}

    def __init__(self, label: str, model: str | None, api_key: str | None, *, effort: str = "medium",
                 max_retries: int = 2, min_max_tokens: int = 16000) -> None:
        super().__init__(label)
        self.model = model or DEFAULT_MODEL
        self.effort = effort
        self.min_max_tokens = min_max_tokens
        self._api_key = api_key
        self.max_retries = max_retries

    def _client(self, timeout_s: float):
        import anthropic

        # No key stored: the SDK falls back to ANTHROPIC_API_KEY or an `ant auth login` profile.
        kw: dict[str, Any] = {"max_retries": self.max_retries, "timeout": timeout_s}
        if self._api_key:
            kw["api_key"] = self._api_key
        return anthropic.Anthropic(**kw)

    def chat(self, messages: list[Message], params: GenerationDefaults, timeout_s: float = 300.0, *,
             cancel: threading.Event | None = None, json_mode: bool = False) -> GenerationResult:
        import anthropic

        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        if json_mode:
            system += "\n\nReturn only the JSON object: no prose before or after it, no code fences."
        convo = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] in ("user", "assistant")]
        # Thinking tokens count against max_tokens, so leave generous room (streaming avoids HTTP timeouts).
        max_tokens = min(64000, max(self.min_max_tokens, params.max_tokens * 4))
        kw: dict[str, Any] = {"model": self.model, "max_tokens": max_tokens, "messages": convo,
                              "output_config": {"effort": self.effort}}
        if system.strip():
            kw["system"] = system
        if self.model in _FALLBACK_MODELS:
            kw["betas"] = ["server-side-fallback-2026-07-01"]
            kw["fallbacks"] = "default"
        client = self._client(max(timeout_s, 60.0))
        t0 = time.perf_counter()
        ttft = None
        parts: list[str] = []
        try:
            stream_fn = client.beta.messages.stream if "betas" in kw else client.messages.stream
            with stream_fn(**kw) as stream:
                for event in stream:
                    if cancel is not None and cancel.is_set():
                        raise ProviderCancelled("Cancelled by user")
                    if event.type == "content_block_delta" and getattr(event.delta, "type", "") == "text_delta":
                        if ttft is None:
                            ttft = (time.perf_counter() - t0) * 1000
                msg = stream.get_final_message()
        except ProviderCancelled:
            raise
        except anthropic.AuthenticationError as e:
            raise ProviderError("Anthropic API key is missing or invalid. Add it in Settings → AI providers.") from e
        except anthropic.PermissionDeniedError as e:
            raise ProviderError(f"Anthropic API key lacks permission: {e.message}") from e
        except anthropic.NotFoundError as e:
            raise ProviderError(f"Unknown Claude model {self.model!r}: {e.message}") from e
        except anthropic.RateLimitError as e:
            raise ProviderError("Anthropic rate limit reached after retries; try again later.") from e
        except anthropic.BadRequestError as e:
            raise ProviderError(f"Anthropic rejected the request: {e.message}") from e
        except anthropic.APITimeoutError as e:
            raise ProviderTimeout(f"Anthropic request timed out after {timeout_s:.0f}s") from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"Anthropic API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderError("Cannot reach the Anthropic API (check the internet connection).") from e
        latency = (time.perf_counter() - t0) * 1000
        if msg.stop_reason == "refusal":
            cat = getattr(getattr(msg, "stop_details", None), "category", None)
            raise ProviderError(f"Claude declined this request (refusal{f': {cat}' if cat else ''}).")
        for block in msg.content:
            if block.type == "text":
                parts.append(block.text)
        u = msg.usage
        out_tok = getattr(u, "output_tokens", None)
        cost = usage_cost(getattr(msg, "model", None) or self.model, u)
        return GenerationResult(
            text="".join(parts), ttft_ms=ttft, latency_ms=latency, completion_tokens=out_tok,
            prompt_tokens=getattr(u, "input_tokens", None),
            tokens_per_s=(out_tok / (latency / 1000)) if out_tok and latency else None,
            finish_reason="length" if msg.stop_reason == "max_tokens" else "stop",
            raw={"cost_usd": cost, "model": getattr(msg, "model", self.model), "request_id": getattr(msg, "_request_id", None),
                 "usage": {"input_tokens": getattr(u, "input_tokens", None), "output_tokens": out_tok,
                           "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", None),
                           "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", None)}},
        )

    def describe(self) -> str:
        return f"anthropic:{self.model}"
