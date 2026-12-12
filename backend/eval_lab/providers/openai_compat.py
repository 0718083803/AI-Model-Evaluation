"""OpenAI-compatible chat completions adapter (also used for llama.cpp's llama-server)."""
from __future__ import annotations

import json
import threading
import time
from typing import Any

import httpx

from ..config import GenerationDefaults
from ..secrets import redact
from .base import ChatProvider, GenerationResult, Message, ProviderCancelled, ProviderError, ProviderTimeout


class OpenAICompatProvider(ChatProvider):
    kind = "openai_compat"
    capabilities = {"streaming": True, "cancellation": True, "json_mode": True, "token_counts": True, "seed": True}

    def __init__(
        self,
        label: str,
        base_url: str,
        model: str,
        api_key: str | None = None,
        is_external: bool = True,
        send_llamacpp_extras: bool = False,
        max_retries: int = 2,
    ) -> None:
        super().__init__(label)
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._api_key = api_key
        self.is_external = is_external
        self.send_extras = send_llamacpp_extras
        self.max_retries = max_retries

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self._api_key:
            h["Authorization"] = f"Bearer {self._api_key}"
        return h

    def _body(self, messages: list[Message], p: GenerationDefaults, stream: bool, json_mode: bool = False) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": p.temperature,
            "top_p": p.top_p,
            "max_tokens": p.max_tokens,
            "stream": stream,
        }
        if p.seed is not None:
            body["seed"] = p.seed
        if stream:
            body["stream_options"] = {"include_usage": True}
        if json_mode:
            # llama-server turns this into a JSON grammar; other servers may ignore it
            body["response_format"] = {"type": "json_object"}
        if self.send_extras:  # llama.cpp server understands these
            if p.top_k is not None:
                body["top_k"] = p.top_k
            body["repeat_penalty"] = p.repeat_penalty
            body["cache_prompt"] = False  # fair per-question timings
        return body

    def chat(self, messages: list[Message], params: GenerationDefaults, timeout_s: float = 300.0, *,
             cancel: threading.Event | None = None, json_mode: bool = False) -> GenerationResult:
        last: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return self._chat_stream(messages, params, timeout_s, cancel, json_mode)
            except (ProviderTimeout, ProviderCancelled):
                raise
            except ProviderError as e:
                last = e
                msg = str(e)
                # retry only transient classes
                if not any(code in msg for code in ("429", "500", "502", "503", "504", "connection")):
                    raise
                time.sleep(min(2 ** attempt, 8))
            except (json.JSONDecodeError, KeyError, IndexError, TypeError, AttributeError) as e:
                raise ProviderError(redact(f"Malformed provider response: {e}", self._api_key)) from e
        raise last or ProviderError("unknown error")

    def _chat_stream(self, messages: list[Message], params: GenerationDefaults, timeout_s: float,
                     cancel: threading.Event | None = None, json_mode: bool = False) -> GenerationResult:
        if cancel is not None and cancel.is_set():
            raise ProviderCancelled("cancelled before start")
        url = f"{self.base_url}/chat/completions"
        t0 = time.perf_counter()
        ttft = None
        parts: list[str] = []
        chunks = 0
        usage: dict[str, Any] = {}
        finish = None
        timeout = httpx.Timeout(timeout_s, connect=15.0)
        try:
            with httpx.Client(timeout=timeout) as client:
                with client.stream("POST", url, headers=self._headers(), json=self._body(messages, params, True, json_mode)) as r:
                    if r.status_code >= 400:
                        body = r.read().decode("utf-8", "replace")[:500]
                        raise ProviderError(redact(f"HTTP {r.status_code}: {body}", self._api_key))
                    ctype = r.headers.get("content-type", "")
                    if "text/event-stream" not in ctype:
                        # server ignored stream=true
                        data = json.loads(r.read())
                        text = data["choices"][0]["message"].get("content") or ""
                        lat = (time.perf_counter() - t0) * 1000
                        u = data.get("usage") or {}
                        ct = u.get("completion_tokens")
                        return GenerationResult(
                            text=text, latency_ms=lat, completion_tokens=ct, prompt_tokens=u.get("prompt_tokens"),
                            tokens_per_s=(ct / (lat / 1000)) if ct and lat else None,
                            token_count_method="reported" if ct else "unavailable",
                            finish_reason=data["choices"][0].get("finish_reason"),
                        )
                    for line in r.iter_lines():
                        if cancel is not None and cancel.is_set():
                            raise ProviderCancelled("cancelled during generation")  # closing the stream stops the server
                        if not line or not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        try:
                            ev = json.loads(payload)
                        except json.JSONDecodeError:
                            continue
                        if ev.get("usage"):
                            usage = ev["usage"]
                        for ch in ev.get("choices") or []:
                            delta = (ch.get("delta") or {}).get("content")
                            if delta:
                                if ttft is None:
                                    ttft = (time.perf_counter() - t0) * 1000
                                parts.append(delta)
                                chunks += 1
                            if ch.get("finish_reason"):
                                finish = ch["finish_reason"]
                        if ev.get("timings"):  # llama.cpp extension
                            usage.setdefault("timings", ev["timings"])
        except httpx.TimeoutException as e:
            raise ProviderTimeout(f"Timed out after {timeout_s}s") from e
        except httpx.HTTPError as e:
            raise ProviderError(redact(f"connection error: {e}", self._api_key)) from e
        latency = (time.perf_counter() - t0) * 1000
        ct = usage.get("completion_tokens")
        method = "reported"
        if not ct:
            ct, method = (chunks, "chunk_count") if chunks else (None, "unavailable")
        tps = None
        timings = usage.get("timings") or {}
        if timings.get("predicted_per_second"):
            tps = float(timings["predicted_per_second"])
        elif ct and ttft is not None and latency > ttft:
            tps = ct / ((latency - ttft) / 1000)
        return GenerationResult(
            text="".join(parts), ttft_ms=ttft, latency_ms=latency, completion_tokens=ct,
            prompt_tokens=usage.get("prompt_tokens"), tokens_per_s=tps, token_count_method=method,
            finish_reason=finish, raw={"timings": timings} if timings else {},
        )

    def health(self) -> dict[str, Any]:
        try:
            r = httpx.get(f"{self.base_url}/models", headers=self._headers(), timeout=10)
            return {"ok": r.status_code < 400, "status": r.status_code}
        except httpx.HTTPError as e:
            return {"ok": False, "error": redact(str(e), self._api_key)}
