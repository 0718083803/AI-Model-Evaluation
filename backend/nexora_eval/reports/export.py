"""CSV / JSON / HTML exports of experiment results."""
from __future__ import annotations

import csv
import html
import io
import json
from typing import Any

from sqlalchemy.orm import Session

from ..orm import Experiment
from ..evaluation.scoring import collect, experiment_summary

CSV_FIELDS = ["response_id", "model_name", "blind_label", "benchmark_version_id", "question_id", "question_number", "split", "repeat",
              "subject", "topic", "difficulty", "question_type", "marks", "outcome", "score", "max_score", "method", "judge_model",
              "needs_human_review", "review_status", "review_comment", "reviewed_at", "response_status", "real_inference",
              "inference_provider", "n_ctx", "started_at", "finished_at", "ttft_ms", "latency_ms", "tokens", "tokens_per_s", "peak_rss_mb",
              "question_text", "response_text", "explanation"]


def _rows(session: Session, exp: Experiment, include_hidden_text: bool) -> list[dict[str, Any]]:
    rows = collect(session, exp)
    if not include_hidden_text:
        for r in rows:
            if r["split"] == "test":
                r["question_text"] = "[hidden test question]"
    return rows


def to_csv(session: Session, exp: Experiment, include_hidden_text: bool = False) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_FIELDS, extrasaction="ignore")
    w.writeheader()
    for r in _rows(session, exp, include_hidden_text):
        w.writerow(r)
    return buf.getvalue()


def to_json(session: Session, exp: Experiment, include_hidden_text: bool = False) -> str:
    return json.dumps({"summary": experiment_summary(session, exp), "responses": _rows(session, exp, include_hidden_text)},
                      indent=2, default=str)


def _fmt(v: Any, suffix: str = "") -> str:
    return "—" if v is None else f"{v}{suffix}"


def to_html(session: Session, exp: Experiment) -> str:
    s = experiment_summary(session, exp)
    e = s["experiment"]
    c = e["config"]
    esc = html.escape
    parts = [f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{esc(e['name'])} — Nexora Eval Lab report</title>
<style>body{{font:14px/1.5 system-ui,Segoe UI,sans-serif;margin:32px;color:#1b2430;max-width:1100px}}
h1{{font-size:22px}}h2{{font-size:17px;margin-top:28px;border-bottom:1px solid #dde3ea;padding-bottom:4px}}
table{{border-collapse:collapse;width:100%;margin:8px 0}}th,td{{border:1px solid #dde3ea;padding:5px 8px;text-align:left;font-size:13px}}
th{{background:#f3f6f9}}.note{{color:#5b6775;font-size:12px}}.warn{{background:#fff6e0;border:1px solid #f0d58a;padding:8px;border-radius:4px}}</style></head><body>
<h1>{esc(e['name'])}</h1>
<p class="note">Experiment {esc(e['id'])} · status {esc(e['status'])} · mode <b>{esc(e['mode'])}</b> · split <b>{esc(e['split'])}</b> ·
repeats {e['repeats']} · created {esc(e['created_at'])} · finished {esc(str(e['finished_at']))}</p>
<p class="note">Benchmarks: {esc(', '.join(e['benchmarks'].values()))}. Prompt: {esc((c.get('prompt_template') or {}).get('name',''))}
v{(c.get('prompt_template') or {}).get('version','')}. Judge: {esc(str((c.get('judge') or {}).get('kind','none')))}
{esc(str((c.get('judge') or {}).get('model_name','')))}. Scoring profile weights: {esc(json.dumps((c.get('scoring_profile') or {}).get('weights')))}.</p>
<p class="note">Generation settings: {esc(json.dumps(c.get('generation')))}</p>"""]
    if any(m["is_dry_run"] for m in s["models"]):
        parts.append('<p class="warn">This experiment includes a dry-run placeholder model. Its results are not model performance.</p>')
    parts.append("<h2>Academic performance</h2><table><tr><th>Model</th><th>Score %</th><th>Marks</th><th>Scored / responses</th>"
                 "<th>Weighted composite</th><th>Failure %</th><th>Needs review</th><th>Real inference</th><th>Human review</th></tr>")
    for m in s["models"]:
        a = m["academic"]
        parts.append(f"<tr><td>{esc(m['model_name'] or '')} <span class='note'>{esc(m['quantization'] or '')}</span></td>"
                     f"<td>{_fmt(a['score_pct'])}</td><td>{a['marks_awarded']}/{a['marks_available']}</td>"
                     f"<td>{a['n_scored']}/{a['n_responses']} ({_fmt(a['coverage_pct'], '%')})</td><td>{_fmt(a['weighted_composite'])}</td>"
                     f"<td>{_fmt(a['failure_rate_pct'])}</td><td>{m['needs_human_review']}</td>"
                     f"<td>{m['real_inference_responses']}/{a['n_responses']}</td>"
                     f"<td>{esc(', '.join(f'{k} {v}' for k, v in (m.get('review_status') or {}).items()))}</td></tr>")
    parts.append("</table><p class='note'>Unscored responses (pending human review or failed evaluation) are excluded from score % and shown as coverage.</p>")
    parts.append("<h2>By subject</h2><table><tr><th>Model</th><th>Subject</th><th>Score %</th><th>Scored/N</th></tr>")
    for m in s["models"]:
        for subj, v in m["by_subject"].items():
            parts.append(f"<tr><td>{esc(m['model_name'] or '')}</td><td>{esc(subj)}</td><td>{_fmt(v['score_pct'])}</td><td>{v['n_scored']}/{v['n']}</td></tr>")
    parts.append("</table><h2>By benchmark</h2><table><tr><th>Model</th><th>Benchmark</th><th>Score %</th><th>Weight</th></tr>")
    for m in s["models"]:
        for vid, b in m["benchmarks"].items():
            parts.append(f"<tr><td>{esc(m['model_name'] or '')}</td><td>{esc(b['name'] or vid)}</td><td>{_fmt(b['score_pct'])}</td>"
                         f"<td>{m['benchmark_weights'].get(vid, 1.0)}</td></tr>")
    parts.append("</table><h2>Deployment metrics (desktop; not Android)</h2><table><tr><th>Model</th><th>Load ms</th><th>Median TTFT ms</th>"
                 "<th>Median latency ms</th><th>Tokens/s</th><th>Peak RSS MB</th><th>File MB</th><th>Timeouts</th><th>Failures</th><th>Crashes</th></tr>")
    for m in s["models"]:
        d = m["deployment"]
        parts.append(f"<tr><td>{esc(m['model_name'] or '')}</td><td>{_fmt(d['load_time_ms'])}</td><td>{_fmt(d['median_ttft_ms'])}</td>"
                     f"<td>{_fmt(d['median_latency_ms'])}</td><td>{_fmt(d['mean_tokens_per_s'])}</td><td>{_fmt(d['peak_rss_mb'])}</td>"
                     f"<td>{_fmt(d['model_file_mb'])}</td><td>{d['timeouts']}</td><td>{d['runtime_failures']}</td><td>{d['crashes']}</td></tr>")
    parts.append("</table><h2>Consistency</h2><table><tr><th>Model</th><th>Repeated Qs</th><th>Outcome agreement</th><th>Score variance</th><th>Format reliability</th></tr>")
    for m in s["models"]:
        cst = m["consistency"]
        parts.append(f"<tr><td>{esc(m['model_name'] or '')}</td><td>{cst.get('repeated_questions')}</td><td>{_fmt(cst.get('outcome_agreement'))}</td>"
                     f"<td>{_fmt(cst.get('mean_score_variance'))}</td><td>{_fmt(cst.get('format_reliability'))}</td></tr>")
    parts.append("</table><p class='note'>Generated reference answers are not official examination-board marking schemes. "
                 "AI-judge scores are estimates; see judge-agreement figures before relying on them. Generated by Nexora Eval Lab.</p></body></html>")
    return "".join(parts)
