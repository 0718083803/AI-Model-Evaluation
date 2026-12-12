"""Dry-run provider. It is NOT a language model: it produces deterministic placeholder output so
the full pipeline (prompting, grading, storage, reports) can be exercised without a model.
Results from it are labelled 'dry-run' everywhere and must never be reported as model
performance."""
from __future__ import annotations

import json
import re
import threading
import time
from typing import Callable

from ..config import GenerationDefaults
from .base import ChatProvider, GenerationResult, Message, ProviderCancelled


class MockProvider(ChatProvider):
    kind = "mock"
    is_external = False
    capabilities = {"streaming": False, "cancellation": True, "json_mode": True, "token_counts": False, "seed": True}

    def __init__(self, label: str = "dry-run", responder: Callable[[list[Message]], str] | None = None) -> None:
        super().__init__(label)
        self.responder = responder or self._default

    @staticmethod
    def _default(messages: list[Message]) -> str:
        user = messages[-1]["content"]
        if "Return ONLY a JSON object" in user and "score_awarded" in user:
            m = re.search(r"Maximum marks:\s*([0-9.]+)", user)
            mx = float(m.group(1)) if m else 1.0
            return json.dumps({
                "score_awarded": 0, "max_marks": mx, "criteria": [], "explanation": "dry-run judge: no real evaluation",
                "factual_errors": [], "missing_points": [], "uncertain": True, "confidence": 0.0, "needs_human_review": True,
                "dimension_scores": {},
            })
        if re.search(r"^\s*A[).:]", user, re.M):
            return "Answer: A"
        return "Dry-run response. This is not a model output."

    def chat(self, messages: list[Message], params: GenerationDefaults, timeout_s: float = 300.0, *,
             cancel: threading.Event | None = None, json_mode: bool = False) -> GenerationResult:
        if cancel is not None and cancel.is_set():
            raise ProviderCancelled("cancelled")
        t0 = time.perf_counter()
        text = self.responder(messages)
        if cancel is not None and cancel.is_set():
            raise ProviderCancelled("cancelled")
        lat = (time.perf_counter() - t0) * 1000
        return GenerationResult(text=text, ttft_ms=lat, latency_ms=lat, completion_tokens=len(text.split()),
                                tokens_per_s=None, token_count_method="unavailable", finish_reason="stop")
