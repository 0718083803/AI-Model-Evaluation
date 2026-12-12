"""Safe, bounded parsers for CSV, JSON, JSONL and XLSX dataset files.

Rules:
* The uploaded bytes are never written to disk; callers pass them in memory.
* Only the first ``max_rows`` records are accepted; larger files are rejected rather than
  silently truncated.
* XLSX support needs ``openpyxl``. When it is not installed the endpoint returns a clear
  message; it never pretends the format was handled.
"""
from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_XLSX_EXPANDED_BYTES = 200 * 1024 * 1024
MAX_ROWS = 50_000
MAX_CELL_CHARS = 100_000
SAFE_FIELD = re.compile(r"[^a-z0-9_]+")

FORMATS = ("csv", "json", "jsonl", "xlsx")
TASK_TYPES = ("qa", "text_generation", "classification", "structured_output", "translation",
              "summarisation", "code_generation", "custom")

INPUT_NAMES = {"prompt", "question", "input", "text", "instruction", "source", "sentence", "context",
               "dialogue", "code", "passage"}
REFERENCE_NAMES = {"answer", "reference", "target", "label", "output", "expected", "solution", "translation",
                   "summary", "completion", "response", "gold", "reference_answer", "expected_output"}
ID_NAMES = {"id", "record_id", "uid", "item_id", "key"}
SPLIT_NAMES = {"split", "partition", "set", "fold"}
META_NAMES = {"category", "subject", "topic", "difficulty", "domain", "tags", "tag", "language", "source",
              "level", "group", "notes", "url"}


class ImportFormatError(ValueError):
    pass


def sanitize_field(name: str) -> str:
    s = SAFE_FIELD.sub("_", str(name).strip().lower()).strip("_")
    if not s:
        s = "field"
    if s[0].isdigit():
        s = f"f_{s}"
    return s[:60]


def _cell(value: Any) -> Any:
    if isinstance(value, str):
        v = value.strip()
        return v[:MAX_CELL_CHARS]
    return value


def _rows_from_csv(data: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    text = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ImportFormatError("The CSV file is not valid text in a supported encoding")
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise ImportFormatError("The CSV file has no header row")
    columns = [str(c).strip() for c in reader.fieldnames if c is not None and str(c).strip()]
    rows = []
    for raw in reader:
        if len(rows) >= MAX_ROWS + 1:
            raise ImportFormatError(f"File has more than {MAX_ROWS:,} rows; split it before importing")
        rows.append({str(k).strip(): _cell(v) for k, v in raw.items() if k is not None and str(k).strip()})
    return columns, rows


def _rows_from_json(data: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ImportFormatError(f"Invalid JSON: {e}") from e
    if isinstance(obj, dict):
        for key in ("data", "records", "items", "rows", "examples"):
            if isinstance(obj.get(key), list):
                obj = obj[key]
                break
        else:
            obj = [obj]
    if not isinstance(obj, list):
        raise ImportFormatError("JSON must be an array of objects or an object with a data/records array")
    if len(obj) > MAX_ROWS:
        raise ImportFormatError(f"File has more than {MAX_ROWS:,} records; split it before importing")
    rows: list[dict[str, Any]] = []
    columns: list[str] = []
    for i, r in enumerate(obj):
        if not isinstance(r, dict):
            raise ImportFormatError(f"Record {i + 1} is not a JSON object")
        clean = {}
        for k, v in r.items():
            key = str(k)[:100]
            clean[key] = _cell(v)
            if key not in columns:
                columns.append(key)
        rows.append(clean)
    return columns, rows


def _rows_from_jsonl(data: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    text = data.decode("utf-8-sig")
    rows, columns = [], []
    for i, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if len(rows) >= MAX_ROWS:
            raise ImportFormatError(f"File has more than {MAX_ROWS:,} records; split it before importing")
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as e:
            raise ImportFormatError(f"Invalid JSON on line {i}: {e}") from e
        if not isinstance(obj, dict):
            raise ImportFormatError(f"Line {i} is not a JSON object")
        clean = {}
        for k, v in obj.items():
            key = str(k)[:100]
            clean[key] = _cell(v)
            if key not in columns:
                columns.append(key)
        rows.append(clean)
    return columns, rows


def _rows_from_xlsx(data: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    import zipfile

    try:
        from openpyxl import load_workbook
    except ImportError as e:
        raise ImportFormatError("XLSX import needs the 'openpyxl' package. Install backend requirements and restart.") from e
    # A small compressed workbook can expand enormously (zip bomb); refuse before parsing.
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            expanded = sum(i.file_size for i in z.infolist())
    except zipfile.BadZipFile as e:
        raise ImportFormatError("The uploaded file is not a valid XLSX workbook") from e
    if expanded > MAX_XLSX_EXPANDED_BYTES:
        raise ImportFormatError(
            f"The workbook expands to more than {MAX_XLSX_EXPANDED_BYTES // (1024 * 1024)} MB when opened; it was not imported")
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:
        raise ImportFormatError(f"Could not read the XLSX workbook: {e}") from e
    ws = wb.active
    it = ws.iter_rows(values_only=True)
    try:
        header = next(it)
    except StopIteration as e:
        raise ImportFormatError("The worksheet is empty") from e
    columns = [str(c).strip() for c in header if c is not None and str(c).strip()]
    rows = []
    for values in it:
        if len(rows) >= MAX_ROWS:
            raise ImportFormatError(f"File has more than {MAX_ROWS:,} rows; split it before importing")
        clean = {columns[i]: _cell(values[i]) for i in range(min(len(columns), len(values))) if columns[i]}
        if any(v not in (None, "") for v in clean.values()):
            rows.append(clean)
    wb.close()
    return columns, rows


def parse_content(filename: str, data: bytes, max_bytes: int = MAX_FILE_BYTES) -> dict[str, Any]:
    if not data:
        raise ImportFormatError("The uploaded file is empty")
    if len(data) > max_bytes:
        raise ImportFormatError(f"File is larger than the {max_bytes // (1024 * 1024)} MB import limit")
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    if ext == "csv":
        columns, rows = _rows_from_csv(data)
        fmt = "csv"
    elif ext in ("json",):
        columns, rows = _rows_from_json(data)
        fmt = "json"
    elif ext in ("jsonl", "ndjson"):
        columns, rows = _rows_from_jsonl(data)
        fmt = "jsonl"
    elif ext in ("xlsx", "xlsm"):
        columns, rows = _rows_from_xlsx(data)
        fmt = "xlsx"
    else:
        raise ImportFormatError("Supported formats: .csv, .json, .jsonl, .ndjson, .xlsx")
    if not rows:
        raise ImportFormatError("No data rows were found")
    return {"format": fmt, "columns": columns, "rows": rows, "row_count": len(rows)}


def suggest_fields(columns: list[str], task_type: str = "qa") -> list[dict[str, Any]]:
    """Heuristic mapping shown as an editable suggestion, never applied silently."""
    fields: list[dict[str, Any]] = []
    used: set[str] = set()

    def add(source: str, target: str, role: str, required: bool = False) -> None:
        if source in used:
            return
        used.add(source)
        fields.append({"source": source, "target": sanitize_field(target or source), "role": role, "required": required,
                       "type": "text"})

    for col in columns:
        key = col.strip().lower().replace(" ", "_").replace("-", "_")
        if key in ID_NAMES:
            add(col, "record_id", "id")
        elif key in SPLIT_NAMES:
            add(col, "split", "split")
    for col in columns:
        key = col.strip().lower().replace(" ", "_").replace("-", "_")
        if key in INPUT_NAMES:
            add(col, "prompt" if not any(f["role"] == "input" for f in fields) else key, "input", True)
    for col in columns:
        key = col.strip().lower().replace(" ", "_").replace("-", "_")
        if key in REFERENCE_NAMES:
            target = "label" if (task_type == "classification" or key == "label") else (
                "json" if task_type == "structured_output" else "answer")
            add(col, target, "reference", required=False)
    for col in columns:
        key = col.strip().lower().replace(" ", "_").replace("-", "_")
        if key in META_NAMES:
            add(col, key, "metadata")
    # Fall back: first unused text column becomes the prompt, second becomes reference for label tasks.
    remaining = [c for c in columns if c not in used]
    if not any(f["role"] == "input" for f in fields) and remaining:
        add(remaining.pop(0), "prompt", "input", True)
    if task_type in ("classification", "structured_output", "qa") and not any(f["role"] == "reference" for f in fields) and remaining:
        add(remaining.pop(0), "label" if task_type == "classification" else "answer", "reference")
    return fields


def preview(filename: str, data: bytes) -> dict[str, Any]:
    parsed = parse_content(filename, data)
    sample = [{k: (v if not isinstance(v, (dict, list)) else json.dumps(v, ensure_ascii=False)[:2000])
               for k, v in r.items()} for r in parsed["rows"][:10]]
    return {
        "filename": filename,
        "format": parsed["format"],
        "columns": parsed["columns"],
        "row_count": parsed["row_count"],
        "sample": sample,
        "suggested_fields": suggest_fields(parsed["columns"], "qa"),
        "limits": {"max_file_mb": MAX_FILE_BYTES // (1024 * 1024), "max_rows": MAX_ROWS},
    }


def field_map(fields: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Validate and normalise a user-confirmed mapping."""
    roles = {"id", "input", "reference", "metadata", "split"}
    seen_targets: set[tuple[str, str]] = set()
    out: dict[str, dict[str, Any]] = {"input": {}, "reference": {}, "metadata": {}, "id": None, "split": None}
    for f in fields:
        source = str(f.get("source") or "").strip()
        role = str(f.get("role") or "").strip()
        target = sanitize_field(str(f.get("target") or source))
        if not source or role not in roles:
            raise ImportFormatError("Every mapped field needs a source column and a valid role")
        if role in ("input", "reference", "metadata"):
            if (role, target) in seen_targets:
                raise ImportFormatError(f"Duplicate {role} field '{target}'")
            seen_targets.add((role, target))
            out[role][target] = {"source": source, "required": bool(f.get("required")), "type": f.get("type") or "text"}
        else:
            out[role] = source
    if not out["input"]:
        raise ImportFormatError("Map at least one column to the input role")
    return out
