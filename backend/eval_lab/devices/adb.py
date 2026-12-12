"""Android device testing over ADB (read-only inspection + result import).

Safety rules:
* Only the `adb` binary configured in Settings (or found on PATH) is executed, with fixed
  argument lists and no shell on the host.
* We never install APKs or push executables. On the device we run only read-only system
  queries (getprop, /proc/meminfo, logcat dump of the companion app's tag).
* Performance numbers come from the companion education app itself (its benchmark mode writes
  a JSON result file that we pull) - we do not invent values. Anything not provided is
  recorded as unavailable. See docs/DEVICE_TESTING.md.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import Any

from ..config import get_settings

SERIAL_RE = re.compile(r"^[A-Za-z0-9._:\-]{1,64}$")
PKG_RE = re.compile(r"^[a-zA-Z][\w]*(\.[a-zA-Z][\w]*)+$")
REMOTE_PATH_RE = re.compile(r"^/(sdcard|storage/emulated/0)/Android/data/[\w.]+/files/[\w./\-]+\.json$")


class AdbError(Exception):
    pass


def adb_path() -> str | None:
    p = get_settings().adb_path
    if p:
        return p if os.path.isfile(p) else None
    return shutil.which("adb")


def _run(args: list[str], timeout: float = 20) -> str:
    exe = adb_path()
    if not exe:
        raise AdbError("adb not found. Install Android platform-tools and set the adb path in Settings.")
    flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout, shell=False, creationflags=flags)
    except subprocess.TimeoutExpired as e:
        raise AdbError(f"adb timed out: {' '.join(args[:3])}") from e
    if r.returncode != 0:
        raise AdbError((r.stderr or r.stdout).strip()[:500])
    return r.stdout


def list_devices() -> list[dict[str, str]]:
    out = _run(["devices", "-l"])
    devs = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            info = {"serial": parts[0], "state": parts[1]}
            for kv in parts[2:]:
                if ":" in kv:
                    k, v = kv.split(":", 1)
                    info[k] = v
            devs.append(info)
    return devs


def _check_serial(serial: str) -> None:
    if not SERIAL_RE.match(serial):
        raise AdbError("Invalid device serial")


def device_info(serial: str) -> dict[str, Any]:
    _check_serial(serial)
    sh = lambda *a: _run(["-s", serial, "shell", *a]).strip()  # noqa: E731
    info: dict[str, Any] = {"serial": serial}
    for key, prop in (("manufacturer", "ro.product.manufacturer"), ("model", "ro.product.model"),
                      ("android_version", "ro.build.version.release"), ("sdk", "ro.build.version.sdk"),
                      ("abi", "ro.product.cpu.abi"), ("soc", "ro.soc.model")):
        try:
            info[key] = sh("getprop", prop) or None
        except AdbError:
            info[key] = None
    try:
        mem = sh("cat", "/proc/meminfo")
        def kb(name: str) -> float | None:
            m = re.search(rf"^{name}:\s+(\d+)\s+kB", mem, re.M)
            return round(int(m.group(1)) / 1024, 1) if m else None
        info["total_mem_mb"], info["available_mem_mb"] = kb("MemTotal"), kb("MemAvailable")
    except AdbError:
        info["total_mem_mb"] = info["available_mem_mb"] = None
    return info


def app_memory_mb(serial: str, package: str) -> float | None:
    _check_serial(serial)
    if not PKG_RE.match(package):
        raise AdbError("Invalid package name")
    out = _run(["-s", serial, "shell", "dumpsys", "meminfo", package], timeout=30)
    m = re.search(r"TOTAL(?:\s+PSS)?:?\s+(\d+)", out)
    return round(int(m.group(1)) / 1024, 1) if m else None


def pull_result_file(serial: str, remote_path: str) -> dict[str, Any]:
    """Read the JSON benchmark result written by the companion app (app-scoped external storage)."""
    _check_serial(serial)
    if not REMOTE_PATH_RE.match(remote_path) or ".." in remote_path:
        raise AdbError("Result path must be a .json file inside an app's Android/data/<pkg>/files directory")
    out = _run(["-s", serial, "exec-out", "cat", remote_path], timeout=30)
    try:
        return json.loads(out)
    except json.JSONDecodeError as e:
        raise AdbError(f"Result file is not valid JSON: {e}") from e


# External contract: the companion Android app still emits this logcat tag. Keep it until
# the app itself is renamed and devices in the field are updated.
COMPANION_LOG_TAG = "NexoraBench"


def logcat_dump(serial: str, tag: str = COMPANION_LOG_TAG, lines: int = 400) -> str:
    _check_serial(serial)
    if not re.match(r"^[A-Za-z0-9_]{1,40}$", tag):
        raise AdbError("Invalid log tag")
    return _run(["-s", serial, "logcat", "-d", "-t", str(lines), "-s", f"{tag}:V"], timeout=30)


RESULT_FIELDS = {
    "load_time_ms": "ms", "first_token_ms": "ms", "tokens_per_s": "tok/s", "peak_memory_mb": "MB",
    "prompt_tokens": "tokens", "generated_tokens": "tokens", "runs": "count", "failures": "count",
}


def normalise_result(data: dict[str, Any]) -> dict[str, Any]:
    """Keep only recognised numeric metrics; everything else is reported as unavailable."""
    out = {}
    for k, unit in RESULT_FIELDS.items():
        v = data.get(k)
        out[k] = {"value": float(v), "unit": unit, "available": True} if isinstance(v, (int, float)) else {"value": None, "unit": unit, "available": False}
    out["model_name"] = data.get("model_name")
    out["runtime"] = data.get("runtime")
    out["app_version"] = data.get("app_version")
    return out
