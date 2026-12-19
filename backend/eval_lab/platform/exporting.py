"""Dataset and experiment exports (CSV, JSON, JSONL, XLSX, PDF, Markdown, HTML).

Unavailable optional formats fail with a precise requirement instead of producing a broken
file. CSV/XLSX cells are guarded against spreadsheet formula injection.
"""
from __future__ import annotations

import csv
import html
import io
import json
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..orm import DatasetRecord, DatasetVersion, Experiment
from . import generic_scoring

FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")


class ExportUnavailable(RuntimeError):
    pass


def safe_cell(value: Any) -> Any:
    if isinstance(value, str) and value.startswith(FORMULA_PREFIX):
        return "'" + value
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return value


def sanitize_url(url: str | None) -> str | None:
    if not url:
        return url
    try:
        p = urlsplit(url)
        return urlunsplit((p.scheme, p.netloc, p.path, "", ""))
    except ValueError:
        return url


def safe_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Remove credentials/signed query strings from exported configuration."""
    def walk(v: Any) -> Any:
        if isinstance(v, dict):
            out = {}
            for k, x in v.items():
                if any(s in k.lower() for s in ("api_key", "secret", "token", "password")):
                    out[k] = "[redacted]"
                elif k == "base_url":
                    out[k] = sanitize_url(x)
                else:
                    out[k] = walk(x)
            return out
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v
    return walk(cfg)


def dataset_rows(session: Session, v: DatasetVersion) -> list[dict[str, Any]]:
    rows = []
    for r in session.scalars(select(DatasetRecord).where(DatasetRecord.version_id == v.id).order_by(DatasetRecord.id)):
        row: dict[str, Any] = {"record_id": r.id, "external_id": r.external_id, "split": r.split}
        for k, val in (r.input or {}).items():
            row[f"input.{k}"] = val
        for k, val in (r.reference or {}).items():
            row[f"reference.{k}"] = val
        for k, val in (r.metadata_json or {}).items():
            row[f"metadata.{k}"] = val
        row["validation_errors"] = "; ".join(r.validation_errors or [])
        rows.append(row)
    return rows


def _columns(rows: list[dict[str, Any]]) -> list[str]:
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    return cols


def rows_to_csv(rows: list[dict[str, Any]], columns: list[str] | None = None) -> str:
    cols = columns or _columns(rows)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: safe_cell(r.get(k)) for k in cols})
    return buf.getvalue()


def rows_to_xlsx(rows: list[dict[str, Any]], sheet: str = "Records", extra_sheets: dict[str, list[dict[str, Any]]] | None = None) -> bytes:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError as e:
        raise ExportUnavailable("XLSX export needs the 'openpyxl' package. Install backend requirements and restart.") from e
    wb = Workbook()
    ws = wb.active
    ws.title = sheet[:31]
    cols = _columns(rows)
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append([safe_cell(r.get(k)) for k in cols])
    ws.freeze_panes = "A2"
    for name, rs in (extra_sheets or {}).items():
        sh = wb.create_sheet(name[:31])
        c2 = _columns(rs)
        sh.append(c2)
        for c in sh[1]:
            c.font = Font(bold=True)
        for r in rs:
            sh.append([safe_cell(r.get(k)) for k in c2])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def dataset_export(session: Session, v: DatasetVersion, fmt: str) -> tuple[bytes | str, str, str]:
    rows = dataset_rows(session, v)
    name = f"dataset-{v.dataset_id}-v{v.version}"
    if fmt == "csv":
        return rows_to_csv(rows), "text/csv", f"{name}.csv"
    if fmt == "json":
        return json.dumps({"version": v.version, "status": v.status, "schema": v.schema_json, "records": rows},
                          ensure_ascii=False, indent=2), "application/json", f"{name}.json"
    if fmt == "jsonl":
        return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows), "application/x-ndjson", f"{name}.jsonl"
    if fmt == "xlsx":
        return rows_to_xlsx(rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{name}.xlsx"
    raise ExportUnavailable("Dataset export supports csv, json, jsonl and xlsx")


def experiment_rows(session: Session, exp: Experiment, reveal: bool = False) -> list[dict[str, Any]]:
    rows = generic_scoring.collect(session, exp, reveal)
    out = []
    for r in rows:
        out.append({
            "record_id": r["record_id"], "external_id": r["external_id"], "split": r["split"],
            "category": r["category"], "difficulty": r["difficulty"], "repeat": r["repeat"],
            "model": r["model_name"], "blind_label": r["blind_label"], "identity_hidden": r["identity_hidden"],
            "response_status": r["response_status"], "outcome": r["outcome"], "score": r["score"],
            "max_score": r["max_score"], "method": r["method"], "evaluator": r["evaluator"],
            "explanation": r["explanation"], "response_text": r["response_text"], "error": r["error"],
            "latency_ms": r["latency_ms"], "ttft_ms": r["ttft_ms"], "input_tokens": r["input_tokens"],
            "completion_tokens": r["tokens"], "tokens_per_s": r["tokens_per_s"],
            "peak_rss_mb": r["peak_rss_mb"], "real_inference": r["real_inference"],
            "inference_provider": r["inference_provider"], "review_status": r["review_status"],
            "started_at": r["started_at"], "finished_at": r["finished_at"],
        })
    return out


def summary_rows(summary: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for m in summary["models"]:
        a = m["academic"]
        d = m["deployment"]
        out.append({
            "model": m["model_name"], "blind_label": m["blind_label"], "runtime": m["runtime"],
            "is_dry_run": m["is_dry_run"], "responses": a["n_responses"], "scored": a["n_scored"],
            "coverage_pct": a["coverage_pct"], "score_pct": a["score_pct"], "outcomes": json.dumps(a["outcomes"]),
            "runtime_failures": a["runtime_failures"], "timeouts": a["timeouts"], "skipped": a["skipped"],
            "evaluation_failures": a["evaluation_failures"], "pending_review": a["pending_review"],
            "median_latency_ms": d["median_latency_ms"], "median_ttft_ms": d["median_ttft_ms"],
            "mean_tokens_per_s": d["mean_tokens_per_s"], "mean_input_tokens": d.get("mean_input_tokens"),
            "total_input_tokens": d.get("total_input_tokens"), "peak_rss_mb": d["peak_rss_mb"],
            "real_inference_responses": m["real_inference_responses"],
        })
    return out


def experiment_export(session: Session, exp: Experiment, fmt: str, reveal: bool = False) -> tuple[bytes | str, str, str]:
    summary = generic_scoring.summary(session, exp, reveal)
    rows = experiment_rows(session, exp, reveal)
    safe_summary = {**summary, "experiment": {**summary["experiment"], "config": safe_config(summary["experiment"]["config"])}}
    name = "experiment-" + "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in exp.name)[:60]
    if fmt == "csv":
        return rows_to_csv(rows), "text/csv", f"{name}.csv"
    if fmt == "json":
        return json.dumps({"summary": safe_summary, "responses": rows}, ensure_ascii=False, indent=2), \
            "application/json", f"{name}.json"
    if fmt == "jsonl":
        return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows), "application/x-ndjson", f"{name}.jsonl"
    if fmt == "xlsx":
        srows = summary_rows(summary)
        failures = [r for r in rows if r["response_status"] in ("timeout", "runtime_failure") or r["outcome"] in ("evaluation_failure", "skipped")]
        reviews = [r for r in rows if r["review_status"] != "pending" or r["outcome"] == "pending_review"]
        meta = [{"metric": "experiment", "value": exp.name}, {"metric": "status", "value": exp.status},
                {"metric": "dataset_version_id", "value": exp.dataset_version_id}, {"metric": "split", "value": exp.split},
                {"metric": "task_type", "value": exp.task_type}, {"metric": "repeats", "value": exp.repeats}]
        return rows_to_xlsx(rows, "Responses", {"Summary": srows, "Failures": failures, "Reviews": reviews,
                                                "Experiment": meta}), \
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{name}.xlsx"
    if fmt in ("md", "markdown"):
        from .reporting import markdown

        return markdown(session, exp, reveal=reveal), "text/markdown", f"{name}.md"
    if fmt == "html":
        md = __import__("importlib").import_module("eval_lab.platform.reporting").markdown(session, exp, reveal=reveal)
        return ("<!doctype html><meta charset='utf-8'><title>" + html.escape(exp.name) +
                "</title><body><pre style='white-space:pre-wrap;font:14px/1.5 system-ui'>" + html.escape(md) +
                "</pre></body>"), "text/html", f"{name}.html"
    if fmt == "pdf":
        return pdf_report(summary, rows), "application/pdf", f"{name}.pdf"
    raise ExportUnavailable("Experiment export supports csv, json, jsonl, xlsx, md, html and pdf")


def pdf_report(summary: dict[str, Any], rows: list[dict[str, Any]]) -> bytes:
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
        from reportlab.lib import colors
    except ImportError as e:
        raise ExportUnavailable("PDF export needs the 'reportlab' package. Install backend requirements and restart.") from e
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=f"Experiment {summary['experiment']['name']}")
    styles = getSampleStyleSheet()
    story = [Paragraph("Experiment report", styles["Title"]),
             Paragraph(html.escape(str(summary["experiment"]["name"])), styles["Heading2"]),
             Paragraph(f"Status: {html.escape(str(summary['experiment']['status']))} · "
                       f"Task: {html.escape(str(summary['experiment'].get('task_type')))} · "
                       f"Split: {html.escape(str(summary['experiment']['split']))}", styles["Normal"]),
             Spacer(1, 12), Paragraph("Dataset", styles["Heading2"]),
             Paragraph(html.escape(f"{summary['dataset'].get('name')} v{summary['dataset'].get('version')} · "
                                   f"{summary['dataset'].get('record_count')} records"), styles["Normal"]),
             Spacer(1, 12), Paragraph("Model summary", styles["Heading2"])]
    head = ["Model", "Scored", "Coverage %", "Score %", "Runtime failures", "Timeouts", "Skipped"]
    body = [head] + [[m["model_name"], str(m["academic"]["n_scored"]), str(m["academic"]["coverage_pct"]),
                      str(m["academic"]["score_pct"]), str(m["academic"]["runtime_failures"]),
                      str(m["academic"]["timeouts"]), str(m["academic"]["skipped"])] for m in summary["models"]]
    t = Table(body, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dce6ef")),
                           ("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 8)]))
    story += [t, Spacer(1, 12), Paragraph("Scored responses", styles["Heading2"])]
    from reportlab.lib.styles import ParagraphStyle

    code_style = styles["Code"] if "Code" in styles else ParagraphStyle("ResponseText", parent=styles["BodyText"], fontSize=8, leading=10)
    for r in rows[:200]:
        story += [Paragraph(html.escape(f"{r['model']} · {r['external_id'] or r['record_id']} · {r['outcome']} · "
                                        f"{r['score']}/{r['max_score']} · {r['method']}"), styles["Heading4"]),
                  Paragraph(html.escape((r["response_text"] or "")[:1200]), code_style), Spacer(1, 6)]
    if len(rows) > 200:
        story += [Paragraph(f"{len(rows) - 200} further responses are in the CSV/JSON exports.", styles["Italic"])]
    doc.build(story)
    return buf.getvalue()
