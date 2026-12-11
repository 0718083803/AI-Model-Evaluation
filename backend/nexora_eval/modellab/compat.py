"""Hardware inspection and conservative model-fit estimates. Estimates are never guarantees."""
from __future__ import annotations

import os
import platform
import shutil
from typing import Any

import psutil


def hardware_info(models_dir: str | None = None) -> dict[str, Any]:
    vm = psutil.virtual_memory()
    info: dict[str, Any] = {
        "os": f"{platform.system()} {platform.release()}",
        "machine": platform.machine(),
        "processor": platform.processor() or None,
        "cpu_logical": psutil.cpu_count(logical=True),
        "cpu_physical": psutil.cpu_count(logical=False),
        "ram_total_mb": round(vm.total / 1048576),
        "ram_available_mb": round(vm.available / 1048576),
        "python": platform.python_version(),
        "gpu": "not detected (GPU detection is not implemented; set GPU offload manually if your llama.cpp build supports it)",
    }
    if models_dir and os.path.isdir(models_dir):
        du = shutil.disk_usage(models_dir)
        info["models_disk_free_mb"] = round(du.free / 1048576)
        info["models_disk_total_mb"] = round(du.total / 1048576)
    return info


def kv_cache_mb(meta: dict[str, Any], n_ctx: int) -> float | None:
    nl, ne, nh, nkv = meta.get("n_layer"), meta.get("n_embd"), meta.get("n_head"), meta.get("n_head_kv")
    if not (nl and ne and nh):
        return None
    nkv = nkv or nh
    head_dim = ne / nh
    return 2 * nl * n_ctx * head_dim * nkv * 2 / 1048576  # K and V, f16


def estimate_fit(file_size_bytes: int | None, meta: dict[str, Any], n_ctx: int = 4096, models_dir: str | None = None) -> dict[str, Any]:
    hw = hardware_info(models_dir)
    if not file_size_bytes:
        return {"verdict": "unknown", "reason": "file size unknown"}
    weights = file_size_bytes / 1048576
    kv = kv_cache_mb(meta, n_ctx)
    overhead = 350.0
    need = weights + (kv if kv is not None else weights * 0.1) + overhead
    total, avail = hw["ram_total_mb"], hw["ram_available_mb"]
    if need > total * 0.9:
        verdict = "insufficient_ram"
    elif need > avail:
        verdict = "tight"  # would need other programs closed
    elif need > avail * 0.75:
        verdict = "probably_ok"
    else:
        verdict = "likely_ok"
    return {
        "verdict": verdict,
        "estimated_ram_mb": round(need),
        "weights_mb": round(weights),
        "kv_cache_mb": round(kv) if kv is not None else None,
        "kv_cache_estimated_from": "model metadata" if kv is not None else "10% of weights (metadata missing)",
        "n_ctx": n_ctx,
        "ram_total_mb": total,
        "ram_available_mb": avail,
        "note": "Estimate only. A model is confirmed to run only after a successful load and test prompt.",
    }
