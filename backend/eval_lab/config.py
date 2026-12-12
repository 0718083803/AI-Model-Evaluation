"""Application configuration.

Non-secret settings live in ``<data_dir>/settings.json``. Secrets (API keys) are never
stored here; see :mod:`eval_lab.secrets`.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Marker file: the document scanner never descends into a directory containing it.
PROJECT_MARKER = ".eval-lab"


def data_dir() -> Path:
    # Legacy variable kept only so existing launch scripts keep working; prefer EVAL_DATA_DIR.
    raw = os.environ.get("EVAL_DATA_DIR") or os.environ.get("NEXORA_DATA_DIR") or PROJECT_ROOT / "data"
    d = Path(raw)
    d.mkdir(parents=True, exist_ok=True)
    return d


class GenerationDefaults(BaseModel):
    temperature: float = Field(0.2, ge=0, le=2)
    top_p: float = Field(0.95, gt=0, le=1)
    top_k: int | None = Field(40, ge=0)
    max_tokens: int = Field(512, ge=1, le=32768)
    n_ctx: int = Field(4096, ge=256, le=262144)
    repeat_penalty: float = Field(1.1, ge=0.5, le=2.5)
    seed: int | None = 42
    threads: int | None = None
    n_gpu_layers: int = Field(0, ge=0)
    batch_size: int | None = Field(512, ge=1)


class AppSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8765
    allow_lan: bool = False  # must be explicitly enabled; default is loopback only
    models_dir: str = ""  # empty -> <data_dir>/models
    document_roots: list[str] = []
    llama_server_path: str = ""  # path to llama.cpp `llama-server` binary
    ollama_url: str = "http://127.0.0.1:11434"
    adb_path: str = ""
    tesseract_path: str = ""
    ocr_enabled: bool = True
    external_ai_enabled: bool = False  # master switch for sending anything to external APIs
    # Permission enforcement for LOCAL processing of documents whose permission is unclear:
    #   "flag"   -> allowed for private local research, operation is recorded and flagged
    #   "strict" -> blocked until permission status permits the operation
    local_permission_policy: str = "flag"
    generator_provider_id: str | None = None
    reference_provider_id: str | None = None
    judge_provider_id: str | None = None
    second_judge_provider_id: str | None = None
    judge_disagreement_threshold: float = 0.25  # fraction of max marks
    generation_defaults: GenerationDefaults = GenerationDefaults()
    huggingface_enabled: bool = True
    default_request_timeout_s: float = 300.0

    def resolved_models_dir(self) -> Path:
        p = Path(self.models_dir) if self.models_dir else data_dir() / "models"
        p.mkdir(parents=True, exist_ok=True)
        return p


_lock = threading.Lock()
_cached: AppSettings | None = None


def settings_path() -> Path:
    return data_dir() / "settings.json"


def get_settings() -> AppSettings:
    global _cached
    with _lock:
        if _cached is None:
            p = settings_path()
            if p.exists():
                try:
                    _cached = AppSettings.model_validate_json(p.read_text(encoding="utf-8"))
                except Exception:  # corrupt file -> keep a backup and start from defaults
                    p.rename(p.with_suffix(".corrupt.json"))
                    _cached = AppSettings()
            else:
                _cached = AppSettings()
        return _cached


def update_settings(patch: dict[str, Any]) -> AppSettings:
    global _cached
    current = get_settings().model_dump()
    for k, v in patch.items():
        if k in current:
            current[k] = v
    new = AppSettings.model_validate(current)
    with _lock:
        tmp = settings_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(new.model_dump(), indent=2), encoding="utf-8")
        os.replace(tmp, settings_path())
        _cached = new
    return new


def reset_settings_cache() -> None:
    global _cached
    with _lock:
        _cached = None
