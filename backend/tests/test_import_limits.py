"""Regression tests for import size/expansion limits (Phase 4 hardening)."""
from __future__ import annotations

import io

import pytest
from fastapi import HTTPException

from eval_lab.api.platform import PreviewIn, _decode
from eval_lab.platform.importers import MAX_XLSX_EXPANDED_BYTES, ImportFormatError, parse_content


def _xlsx_bytes() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["question", "answer"])
    ws.append(["What is 2+2?", "4"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_xlsx_with_oversized_declared_expansion_is_refused():
    data = bytearray(_xlsx_bytes())
    sig = data.find(b"PK\x01\x02")
    assert sig >= 0
    data[sig + 24:sig + 28] = (MAX_XLSX_EXPANDED_BYTES + 1).to_bytes(4, "little")
    with pytest.raises(ImportFormatError, match="expands to more than"):
        parse_content("bomb.xlsx", bytes(data))


def test_invalid_xlsx_archive_is_refused_cleanly():
    with pytest.raises(ImportFormatError, match="not a valid XLSX"):
        parse_content("broken.xlsx", b"definitely not a zip archive")


def test_text_import_cap_is_enforced_before_encoding():
    body = PreviewIn(filename="rows.csv", content_text="x" * (10 * 1024 * 1024 + 1))
    with pytest.raises(HTTPException) as exc:
        _decode(body)
    assert exc.value.status_code == 400 and "too large" in str(exc.value.detail)
