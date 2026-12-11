"""Human-readable Markdown report for the controlled smoke test (and similar small runs)."""
from __future__ import annotations

import platform
import statistics
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import __version__
from ..evaluation.scoring import collect, experiment_summary
from ..orm import BenchmarkQuestion, Experiment, ExperimentModel, LLMModel, ModelFile

STATUS_LABEL = {"ok": "completed", "empty": "failed (empty answer)", "timeout": "failed (timeout)",
                "runtime_failure": "failed (runtime error)"}


def _f(v: Any, nd: int = 1) -> str:
    return "—" if v is None else f"{v:.{nd}f}" if isinstance(v, float) else str(v)


def _cell(text: Any) -> str:
    return str(text if text is not None else "—").replace("|", "\\|").replace("\n", " ")


def _fence(text: str) -> str:
    body = (text or "").replace("\r\n", "\n").strip()
    return f"````text\n{body}\n````"


def _review_needed(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in rows if r["needs_human_review"]]


def _findings(rows: list[dict[str, Any]]) -> list[str]:
    out: list[str] = []
    for r in rows:
        raw = r.get("marker_raw") or {}
        flags = [f for f in (raw.get("flags") or []) if f != "partial_factual_coverage"]
        if flags:
            out.append(f"**{r['question_number']}** ({r['subject']}): {', '.join(flags)}.")
    return out


def smoke_markdown(session: Session, exp: Experiment) -> str:
    s = experiment_summary(session, exp)
    rows = sorted(collect(session, exp), key=lambda r: (r["question_number"] or "", r["repeat"]))
    e = s["experiment"]
    m = s["models"][0] if s["models"] else None
    em: ExperimentModel | None = exp.models[0] if exp.models else None
    snap = em.model_snapshot if em else {}
    model = session.get(LLMModel, em.model_id) if em and em.model_id else None
    files = [f for f in (model.files if model else []) if f.status == "present"]
    refs: dict[str, str] = {}
    for vid in exp.benchmark_version_ids:
        for bq in session.scalars(select(BenchmarkQuestion).where(BenchmarkQuestion.version_id == vid)):
            ans = (bq.snapshot or {}).get("answer") or {}
            texts = [t.strip() for t in (ans.get("working"), ans.get("text")) if (t or "").strip()]
            refs[bq.id] = "\n".join(dict.fromkeys(texts))

    ok_rows = [r for r in rows if r["response_status"] == "ok"]
    real_rows = [r for r in rows if r["real_inference"]]
    lat = [r["latency_ms"] for r in real_rows if r["latency_ms"]]
    tps = [r["tokens_per_s"] for r in real_rows if r["tokens_per_s"]]
    gen = (exp.config.get("generation") or {})
    n_ctx = next((r["n_ctx"] for r in rows if r["n_ctx"]), None)
    acad = m["academic"] if m else {}
    dep = m["deployment"] if m else {}
    started = exp.started_at or exp.created_at
    total_s = ((exp.finished_at - started).total_seconds()) if exp.finished_at else None

    L: list[str] = []
    L.append(f"# {exp.name} — preliminary smoke-test report")
    L.append("")
    L.append("> **Preliminary smoke test.** This report covers one small language model on ten fixed questions. "
             "It is a check that the submission → inference → marking → reporting workflow works, "
             "not a measure of the model's general academic competence. The reference answers are written for this test, "
             "not official examination-board marking schemes, and the scores come from a small deterministic marker.")
    L.append("")
    L.append(f"Generated {datetime.now().isoformat(timespec='seconds')} by Nexora Eval Lab {__version__}. "
             f"Experiment `{exp.id}` · status **{e['status']}** · split **{e['split']}** · repeats {e['repeats']}.")
    L.append("")
    L.append("## Model and runtime")
    L.append("")
    L.append("| Field | Value |")
    L.append("|---|---|")
    L.append(f"| Model | {_cell(snap.get('name'))} |")
    L.append(f"| Model id | `{_cell(snap.get('id') or (model.id if model else None))}` |")
    L.append(f"| Version / quantisation | {_cell(snap.get('version'))} / {_cell(snap.get('quantization'))} |")
    L.append(f"| Architecture / parameters | {_cell(snap.get('architecture'))} / {_cell(snap.get('parameter_count'))} |")
    L.append(f"| Runtime | {_cell(snap.get('runtime'))} (app-managed llama-server) |")
    L.append(f"| File | {_cell(files[0].filename if files else None)} · {_f((files[0].size_bytes or 0) / 1048576) if files else '—'} MB |")
    L.append(f"| SHA-256 | `{_cell(files[0].sha256 if files else None)}` |")
    L.append(f"| Registry verification | {_cell(model.verification_status if model else None)} |")
    L.append(f"| Inference provider (per response) | {_cell(rows[0]['inference_provider'] if rows else None)} |")
    L.append(f"| Context length | {_cell(n_ctx)} |")
    L.append(f"| Generation settings | temperature {_cell(gen.get('temperature'))}, max tokens {_cell(gen.get('max_tokens'))}, "
             f"seed {_cell(gen.get('seed'))}, top_p {_cell(gen.get('top_p'))}, top_k {_cell(gen.get('top_k'))} |")
    L.append(f"| Hardware | {platform.system()} {platform.machine()}, Python {platform.python_version()}, "
             f"{_f(dep.get('model_file_mb'))} MB model file |")
    L.append("")
    if rows and len(real_rows) == len(rows):
        real_msg = (f"All {len(real_rows)}/{len(rows)} responses came from a non-mock runtime with `real_inference` set; "
                    "no mocked, cached or fallback answer is counted. ")
    else:
        real_msg = f"{len(real_rows)}/{len(rows)} responses carry the `real_inference` flag. "
    L.append("**Genuine inference check.** " + real_msg
             + "The provider recorded on each response is the inference source; see the per-question fields below.")
    L.append("")
    L.append("## Evaluation summary")
    L.append("")
    L.append(f"- Responses recorded: {len(rows)} across {len({r['benchmark_question_id'] for r in rows})} distinct questions; "
             f"{len(ok_rows)} completed (status ok), {len(rows) - len(ok_rows)} failed.")
    L.append(f"- Scored responses: {acad.get('n_scored')} of {acad.get('n_responses')} "
             f"(coverage {_f(acad.get('coverage_pct'))}%).")
    L.append(f"- **Overall score: {_f(acad.get('marks_awarded'))} / {_f(acad.get('marks_available'))} "
             f"= {_f(acad.get('score_pct'))}%**.")
    L.append(f"- Outcome counts: {', '.join(f'{k} {v}' for k, v in sorted((acad.get('outcomes') or {}).items())) or '—'}.")
    L.append(f"- Average response time: {_f(statistics.mean(lat), 0) if lat else '—'} ms "
             f"(median {_f(dep.get('median_latency_ms'), 0)} ms; median TTFT {_f(dep.get('median_ttft_ms'), 0)} ms).")
    L.append(f"- Average generation speed: {_f(statistics.mean(tps), 2) if tps else '—'} tokens/s.")
    L.append(f"- Experiment wall time: {_f(total_s, 0) if total_s is not None else '—'} s "
             f"(model load {_f(dep.get('load_time_ms'), 0)} ms).")
    L.append(f"- Flagged for human review by the marker: {len(_review_needed(rows))}.")
    L.append("")
    L.append("### By subject")
    L.append("")
    L.append("| Subject | Questions | Scored | Score |")
    L.append("|---|---:|---:|---:|")
    for subj, v in (m.get("by_subject") or {}).items():
        L.append(f"| {_cell(subj)} | {v['n']} | {v['n_scored']} | {_f(v['score_pct'])}% |")
    L.append("")
    L.append("### Four marking dimensions")
    L.append("")
    L.append("| Dimension | Mean (0–5) | Responses measured |")
    L.append("|---|---:|---:|")
    for name, d in (acad.get("dimensions") or {}).items():
        L.append(f"| {_cell(name)} | {_f(d.get('mean'), 2)} | {d.get('n')} |")
    L.append("")
    L.append("## Question-level results")
    L.append("")
    L.append("| ID | Subject | Score | Outcome | Review | Latency ms | Tokens/s | Response status |")
    L.append("|---|---|---:|---|---|---:|---:|---|")
    for r in rows:
        L.append(f"| {_cell(r['question_number'])} | {_cell(r['subject'])} | {_f(r['score'])}/{_f(r['max_score'], 0)} | "
                 f"{_cell(r['outcome'])} | {_cell(r['review_status'])} | {_f(r['latency_ms'], 0)} | "
                 f"{_f(r['tokens_per_s'], 1)} | {_cell(STATUS_LABEL.get(r['response_status'], r['response_status']))} |")
    L.append("")
    for r in rows:
        raw = r.get("marker_raw") or {}
        L.append(f"### {r['question_number']} — {r['subject']} — {_f(r['score'])}/{_f(r['max_score'], 0)} "
                 f"({r['outcome']})")
        L.append("")
        L.append(f"**Prompt.** {r['question_text']}")
        L.append("")
        L.append(f"**Response.** {_cell(STATUS_LABEL.get(r['response_status'], r['response_status']))}, "
                 f"provider `{r['inference_provider']}`, started {r['started_at']}, finished {r['finished_at']}, "
                 f"latency {_f(r['latency_ms'], 0)} ms, {_f(r['tokens'], 0)} tokens, {_f(r['tokens_per_s'], 2)} tokens/s, "
                 f"peak RSS {_f(r['peak_rss_mb'])} MB. Real inference: **{'yes' if r['real_inference'] else 'no'}**.")
        L.append("")
        L.append(_fence(r["response_text"] or (r["error"] or "(no response text)")))
        L.append("")
        L.append(f"**Reference answer.**\n\n{_fence(refs.get(r['benchmark_question_id'], '(not recorded)'))}")
        L.append("")
        L.append(f"**Marking explanation.** {r['explanation'] or '—'}")
        L.append("")
        if raw:
            dims = raw.get("dimensions") or {}
            L.append(f"Dimensions: factual {_f(dims.get('factual'))}/5, completeness {_f(dims.get('completeness'))}/5, "
                     f"explanation {_f(dims.get('reasoning'))}/5, instruction {_f(dims.get('instruction'))}/5. "
                     f"Concepts hit: {', '.join(raw.get('concept_hits') or []) or '—'}; "
                     f"missing: {', '.join(raw.get('missing_concepts') or []) or '—'}; "
                     f"steps hit: {', '.join(raw.get('steps_hit') or []) or '—'}.")
            L.append("")
        L.append(f"**Human review.** Status `{r['review_status']}`"
                 + (f" — {r['review_comment']}" if r["review_comment"] else "")
                 + (f" (reviewed {r['reviewed_at']})" if r["reviewed_at"] else "")
                 + ". Human review is kept separate from the model score and does not change it.")
        L.append("")
    L.append("## Findings")
    L.append("")
    if _findings(rows):
        L.extend(f"- {f}" for f in _findings(rows))
    else:
        L.append("- No marker flags were raised.")
    L.append("")
    L.append(f"- Runtime: {dep.get('timeouts', 0)} timeouts, {dep.get('runtime_failures', 0)} runtime failures, "
             f"{dep.get('crashes', 0)} crashes; load status {_cell(dep.get('load_status'))}.")
    if dep.get("load_error"):
        L.append(f"- Load error: {dep['load_error']}")
    L.append(f"- All responses used one model and one set of generation settings; no external API was used.")
    L.append("")
    L.append("## Recommendations")
    L.append("")
    L.append("1. Read the flagged questions first; the deterministic marker can miss paraphrases and cannot judge "
             "open-ended scientific writing in general.")
    L.append("2. Use human review (pending/accepted/rejected/needs correction) to record your own judgement separately "
             "from the score.")
    L.append("3. Re-run the same experiment with unchanged settings before comparing models; one repeat of ten questions "
             "is not a stable estimate.")
    L.append("4. Scale up only after the workflow, persistence and reporting have been verified with this small set.")
    L.append("")
    L.append(f"_Generated by Nexora Eval Lab {__version__}. Scores are estimates from a transparent rule-based marker, "
             "not official examination results._")
    return "\n".join(L)
