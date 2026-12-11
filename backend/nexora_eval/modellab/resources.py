"""Conservative resource safeguards for a low-resource Windows PC.

Rules (deliberately cautious; estimates are never guarantees):

* A model may start only if its estimated memory need plus a safety margin fits in the RAM that
  is available now (plus the RAM the app would free by unloading its own resident model first).
* While any *other* model runtime (a llama-server or Ollama runner this process did not start)
  is running, starting another model is blocked: two large model processes must not run at once.
* Downloads need the file size plus a disk margin to be free.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import psutil

from ..providers.base import ProviderError
from .compat import estimate_fit, hardware_info

RUNTIME_NAMES = ("llama-server", "llama-cli", "ollama_llama_server", "ollama runner")
SAFETY_MARGIN_MIN_MB = 512      # always keep at least this much RAM free after loading
SAFETY_MARGIN_FRACTION = 0.07   # ... or this fraction of total RAM, whichever is larger
DISK_MARGIN_MB = 1024


class ResourceBlocked(ProviderError):
    def __init__(self, assessment: dict[str, Any]) -> None:
        self.assessment = assessment
        super().__init__("; ".join(assessment.get("reasons") or ["insufficient resources"]))


def runtime_processes(owned_pid: int | None = None) -> list[dict[str, Any]]:
    """Model-runtime processes currently running on this computer."""
    out = []
    for p in psutil.process_iter(["pid", "name", "cmdline", "memory_info"]):
        try:
            name = (p.info["name"] or "").lower()
            cmd = " ".join(p.info["cmdline"] or []).lower()
            is_runtime = any(n in name for n in ("llama-server", "llama-cli", "ollama_llama_server")) or (
                "ollama" in name and " runner" in cmd)
            if not is_runtime:
                continue
            out.append({
                "pid": p.info["pid"], "name": p.info["name"],
                "rss_mb": round((p.info["memory_info"].rss if p.info["memory_info"] else 0) / 1048576),
                "owned_by_this_app": owned_pid is not None and p.info["pid"] == owned_pid,
                "model": _model_arg(p.info["cmdline"] or []),
            })
        except (psutil.Error, TypeError):
            continue
    return out


def _model_arg(cmd: list[str]) -> str | None:
    for i, a in enumerate(cmd):
        if a in ("-m", "--model") and i + 1 < len(cmd):
            return Path(cmd[i + 1]).name
    return None


def assess_model_start(file_size_bytes: int | None, meta: dict[str, Any], n_ctx: int, *,
                       owned_pid: int | None = None, owned_rss_mb: float | None = None,
                       allow_foreign_runtime: bool = False,
                       hw: dict[str, Any] | None = None, processes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    hw = hw or hardware_info()
    fit = estimate_fit(file_size_bytes, meta, n_ctx) if file_size_bytes else {"verdict": "unknown"}
    procs = processes if processes is not None else runtime_processes(owned_pid)
    total = hw["ram_total_mb"]
    avail = hw["ram_available_mb"]
    reclaim = float(owned_rss_mb or 0)  # our own resident model is unloaded before a new one starts
    margin = max(SAFETY_MARGIN_MIN_MB, total * SAFETY_MARGIN_FRACTION)
    need = fit.get("estimated_ram_mb")
    reasons: list[str] = []
    warnings: list[str] = []
    if need is None:
        reasons.append("Model memory need could not be estimated (file size unknown)")
    else:
        if need > total * 0.6:
            reasons.append(f"Model needs ~{need} MB, more than 60% of this computer's {total} MB RAM")
        if need + margin > avail + reclaim:
            reasons.append(f"Not enough free RAM: model needs ~{need} MB plus a {margin:.0f} MB safety margin, "
                           f"but only ~{avail + reclaim:.0f} MB is available. Close other programs and try again.")
    foreign = [p for p in procs if not p["owned_by_this_app"]]
    if foreign:
        msg = "Another model runtime is already running: " + ", ".join(
            f"{p['name']} (pid {p['pid']}{', ' + p['model'] if p.get('model') else ''})" for p in foreign)
        if allow_foreign_runtime:
            warnings.append(msg + ". Allowed by explicit override.")
        else:
            reasons.append(msg + ". Stop it (or unload its model) before starting another one.")
    return {
        "allowed": not reasons, "reasons": reasons, "warnings": warnings,
        "estimated_ram_mb": need, "safety_margin_mb": round(margin), "ram_available_mb": avail,
        "ram_reclaimable_mb": round(reclaim), "ram_total_mb": total, "n_ctx": n_ctx,
        "runtime_processes": procs, "estimate": fit,
        "note": "Conservative estimate. Success is confirmed only by a real load and test prompt.",
    }


def assess_download(size_bytes: int | None, dest_dir: str | Path) -> dict[str, Any]:
    free_mb = shutil.disk_usage(dest_dir).free / 1048576
    if not size_bytes:
        return {"allowed": False, "reasons": ["Download size unknown; cannot check disk space"], "disk_free_mb": round(free_mb)}
    need = size_bytes / 1048576
    ok = need + DISK_MARGIN_MB <= free_mb
    return {"allowed": ok, "size_mb": round(need), "disk_free_mb": round(free_mb), "disk_margin_mb": DISK_MARGIN_MB,
            "reasons": [] if ok else [f"Not enough disk: need {need:.0f} MB + {DISK_MARGIN_MB} MB margin, {free_mb:.0f} MB free"]}


def resource_snapshot(owned_pid: int | None = None, models_dir: str | None = None) -> dict[str, Any]:
    hw = hardware_info(models_dir)
    return {**hw, "runtime_processes": runtime_processes(owned_pid)}
