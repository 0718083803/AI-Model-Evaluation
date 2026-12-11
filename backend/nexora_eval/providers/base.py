"""Provider-independent chat inference interface."""
from __future__ import annotations

import abc
import threading
from dataclasses import dataclass, field
from typing import Any

from ..config import GenerationDefaults


class ProviderError(Exception):
    """Runtime failure talking to a model/provider."""


class ProviderTimeout(ProviderError):
    pass


class ProviderCancelled(ProviderError):
    """The caller cancelled the request (the stream is closed, which stops llama-server generating)."""


@dataclass
class GenerationResult:
    text: str
    ttft_ms: float | None = None
    latency_ms: float | None = None
    completion_tokens: int | None = None
    prompt_tokens: int | None = None
    tokens_per_s: float | None = None
    token_count_method: str = "reported"  # reported | chunk_count | unavailable
    finish_reason: str | None = None
    peak_rss_mb: float | None = None
    raw: dict[str, Any] = field(default_factory=dict)


Message = dict[str, str]  # {"role": "system"|"user"|"assistant", "content": "..."}


class ChatProvider(abc.ABC):
    """Common interface for every model runtime (llama.cpp, Ollama, OpenAI-compatible, mock).

    ``cancel``: an Event the caller may set to abort an in-flight generation.
    ``json_mode``: ask the runtime to constrain output to JSON when it supports that; callers must
    still parse and validate the text, because support differs per runtime and per model.
    """

    #: True if calling this provider sends data off this computer.
    is_external: bool = False
    kind: str = "base"
    #: What this runtime supports. Do not assume every model/runtime supports the same things.
    capabilities: dict[str, bool] = {"streaming": False, "cancellation": False, "json_mode": False,
                                     "token_counts": False, "seed": False}

    def __init__(self, label: str) -> None:
        self.label = label

    @abc.abstractmethod
    def chat(self, messages: list[Message], params: GenerationDefaults, timeout_s: float = 300.0, *,
             cancel: threading.Event | None = None, json_mode: bool = False) -> GenerationResult: ...

    def health(self) -> dict[str, Any]:
        return {"ok": True}

    def describe(self) -> str:
        return f"{self.kind}:{self.label}"
