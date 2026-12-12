from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_session
from ..devices import adb
from ..orm import DeviceTest, HardwareMeasurement, audit
from .common import bad, row

router = APIRouter(prefix="/api/devices")


def _wrap(fn, *a):  # noqa: ANN001, ANN002
    try:
        return fn(*a)
    except adb.AdbError as e:
        raise bad(str(e)) from e


@router.get("")
def devices() -> dict[str, Any]:
    if not adb.adb_path():
        return {"adb": None, "devices": [], "note": "adb not found. Install Android platform-tools and set its path in Settings."}
    return {"adb": adb.adb_path(), "devices": _wrap(adb.list_devices)}


@router.get("/{serial}/info")
def info(serial: str) -> dict[str, Any]:
    return _wrap(adb.device_info, serial)


class DeviceTestIn(BaseModel):
    serial: str
    result_path: str | None = None  # JSON written by the companion app's benchmark mode
    package: str | None = None  # companion app package name, used to read app memory
    model_name: str | None = None
    model_size_bytes: int | None = None
    manual_results: dict[str, Any] | None = None  # numbers typed in by the user from the app's screen
    notes: str | None = None


@router.post("/tests")
def record_test(body: DeviceTestIn, s: Session = Depends(get_session)) -> dict[str, Any]:
    info = _wrap(adb.device_info, body.serial)
    raw: dict[str, Any] = {}
    source = "none"
    if body.result_path:
        raw = _wrap(adb.pull_result_file, body.serial, body.result_path)
        source = "device_result_file"
    elif body.manual_results:
        raw = body.manual_results
        source = "manual_entry"
    results = adb.normalise_result(raw)
    if body.package:
        mem = _wrap(adb.app_memory_mb, body.serial, body.package)
        results["app_pss_after_test_mb"] = {"value": mem, "unit": "MB", "available": mem is not None,
                                            "note": "Measured after the test, not a peak"}
    logs = ""
    try:
        logs = adb.logcat_dump(body.serial)
    except adb.AdbError as e:
        logs = f"(logcat unavailable: {e})"
    t = DeviceTest(serial=body.serial, device_model=f"{info.get('manufacturer') or ''} {info.get('model') or ''}".strip(),
                   android_version=info.get("android_version"), total_mem_mb=info.get("total_mem_mb"),
                   available_mem_mb=info.get("available_mem_mb"), model_name=body.model_name or results.get("model_name"),
                   model_size_bytes=body.model_size_bytes, status="recorded" if source != "none" else "device_info_only",
                   results={"source": source, "metrics": results, "device": info, "notes": body.notes}, logs=logs[-20000:])
    s.add(t)
    s.flush()
    for k, v in results.items():
        if isinstance(v, dict) and "available" in v:
            s.add(HardwareMeasurement(device_test_id=t.id, metric=k, value=v["value"], unit=v["unit"], available=v["available"], note=v.get("note")))
    audit(s, "device.test_recorded", "device_test", t.id, source=source)
    return row(t)


@router.get("/tests/list")
def tests(s: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return [row(t, {"logs"}) for t in s.scalars(select(DeviceTest).order_by(DeviceTest.created_at.desc()))]
