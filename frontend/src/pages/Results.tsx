import { Fragment, useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, qs } from "../api";
import { Badge, Bars, Empty, Field, Loading, Modal, PageHead, Panel, Tabs, fmt, useAction, useLoad } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

export default function Results() {
  const { id } = useParams();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") || (id ? "experiment" : "leaderboards");
  const nav = useNavigate();
  const ws = useActiveWorkspaceId();
  const { data: exps } = useLoad(() => api.get(`/api/experiments${qs({ workspace_id: ws })}`), [ws]);
  return (
    <>
      <PageHead title="Results & Leaderboards" desc="Academic scores, subject breakdowns, deployment metrics and consistency are reported separately. Unscored answers (pending human marking) are shown as coverage, never silently counted.">
        <select value={id || ""} onChange={(e) => nav(e.target.value ? `/results/${e.target.value}` : "/results")} style={{ width: 320 }}>
          <option value="">Choose experiment…</option>
          {exps?.map((e: any) => <option key={e.id} value={e.id}>{e.name} ({e.status})</option>)}
        </select>
      </PageHead>
      <Tabs tabs={[...(id ? [{ id: "experiment", label: "Experiment" }, { id: "responses", label: "Answers & marking" }] : []), { id: "compare", label: "Question-by-question" }, { id: "leaderboards", label: "Leaderboards" }, { id: "judge", label: "Judge reliability" }]} value={tab} onChange={(t) => setSp({ tab: t })} />
      {tab === "experiment" && id && <ExperimentView id={id} />}
      {tab === "responses" && id && <Responses id={id} />}
      {tab === "compare" && <Compare exps={exps || []} initial={id} />}
      {tab === "leaderboards" && <Leaderboards />}
      {tab === "judge" && <JudgeReliability />}
    </>
  );
}

function ExperimentView({ id }: { id: string }) {
  const ws = useActiveWorkspaceId();
  const { data: s, error, reload } = useLoad(() => api.get(`/api/experiments/${id}${qs({ workspace_id: ws })}`), [id, ws]);
  const { busy, run } = useAction();
  const running = s && ["running", "queued"].includes(s.experiment.status);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(reload, 3000);
    return () => clearInterval(t);
  }, [running, reload]);
  if (!s) return <Loading error={error} />;
  const e = s.experiment;
  const c = e.config;
  return (
    <>
      <Panel title={<>{e.name} <Badge v={e.status} /></>} actions={
        <>
          {["cancelled", "failed", "completed_with_failures", "draft", "interrupted"].includes(e.status) && <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/experiments/${id}/start?workspace_id=${ws}`), "Resuming — finished answers are kept").then(reload)}>Resume / re-run missing</button>}
          <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/experiments/${id}/rejudge?workspace_id=${ws}`, {}), "Re-evaluating pending answers")}>Re-evaluate pending</button>
          <a className="btn small" href={`/api/experiments/${id}/export.html?workspace_id=${ws}`} target="_blank" rel="noreferrer">HTML report</a>
          <a className="btn small" href={`/api/experiments/${id}/export.csv?workspace_id=${ws}`}>CSV</a>
          <a className="btn small" href={`/api/experiments/${id}/export.json?workspace_id=${ws}`}>JSON</a>
        </>
      }>
        <div className="small muted">
          Mode <b>{e.mode === "education_integrated" ? "Education-integrated (retrieval + tutor prompt)" : "model-only"}</b> · split <b>{e.split}</b> · {e.repeats} run(s) · benchmarks {Object.values(e.benchmarks).join(", ")} ·
          prompt {c.prompt_template?.name} v{c.prompt_template?.version} · judge {c.judge ? `${c.judge.name} (${c.judge.model_name})` : "none (human marking)"}{c.second_judge ? ` + ${c.second_judge.name}` : ""} · temp {c.generation?.temperature} · max tokens {c.generation?.max_tokens} · seed {String(c.generation?.seed)} · ctx {c.generation?.n_ctx}
        </div>
        {s.models.some((m: any) => m.is_dry_run) && <div className="note warn" style={{ marginTop: 8 }}>Includes a dry-run placeholder model — its results are not model performance.</div>}
      </Panel>

      <Panel tight title="Academic performance">
        <table className="t">
          <thead><tr><th>Model</th><th className="num">Score</th><th className="num">Marks</th><th className="num">Coverage</th><th className="num">Weighted composite</th><th>Outcomes</th><th className="num">Failures</th><th className="num">Needs review</th><th className="num">Real inference</th><th>Human review</th></tr></thead>
          <tbody>
            {s.models.map((m: any) => {
              const a = m.academic;
              return (
                <tr key={m.experiment_model_id}>
                  <td>{m.model_name} <span className="muted small">{m.quantization} {fmt.params(m.parameter_count)}</span></td>
                  <td className="num"><b>{fmt.pct(a.score_pct)}</b></td>
                  <td className="num">{a.marks_awarded}/{a.marks_available}</td>
                  <td className="num">{a.n_scored}/{a.n_responses} ({fmt.pct(a.coverage_pct)})</td>
                  <td className="num" title={a.weights_note || ""}>{a.weighted_composite ?? "—"}</td>
                  <td className="small">{Object.entries(a.outcomes).map(([k, n]: any) => <Badge key={k} v={`${k.replace(/_/g, " ")} ${n}`} tone={k === "correct" ? "ok" : k.includes("partial") || k.includes("pending") ? "warn" : "bad"} />)}</td>
                  <td className="num">{fmt.pct(a.failure_rate_pct)}</td>
                  <td className="num">{m.needs_human_review}</td>
                  <td className="num">{m.real_inference_responses}/{a.n_responses}</td>
                  <td className="small">{Object.entries(m.review_status || {}).map(([k, n]: any) => <Badge key={k} v={`${k.replace(/_/g, " ")} ${n}`} />)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <div className="small muted" style={{ padding: "6px 14px" }}>Weighted composite uses only the scoring dimensions that were actually measured (deterministic items measure correctness only); weights: {JSON.stringify(c.scoring_profile?.weights)}</div>
      </Panel>

      <div className="grid2">
        {s.models.map((m: any) => (
          <Panel key={m.experiment_model_id} title={`${m.model_name} — by subject`}>
            <Bars items={Object.entries(m.by_subject).map(([k, v]: any) => ({ label: `${k} (n=${v.n_scored})`, value: v.score_pct === null ? null : Math.round(v.score_pct * 10) / 10 }))} />
            <h3>By benchmark</h3>
            <Bars items={Object.values(m.benchmarks).map((b: any) => ({ label: b.name, value: b.score_pct === null ? null : Math.round(b.score_pct * 10) / 10 }))} />
            <div className="small muted">Overall (benchmark-weighted): {fmt.pct(m.overall_benchmark_weighted_pct)}</div>
            <h3>By question type</h3>
            <Bars items={Object.entries(m.by_question_type).map(([k, v]: any) => ({ label: `${k} (n=${v.n_scored})`, value: v.score_pct === null ? null : Math.round(v.score_pct * 10) / 10 }))} />
            <h3>By difficulty</h3>
            <Bars items={Object.entries(m.by_difficulty).map(([k, v]: any) => ({ label: `${k} (n=${v.n_scored})`, value: v.score_pct === null ? null : Math.round(v.score_pct * 10) / 10 }))} />
            <h3>Judge dimensions (0–1)</h3>
            <Bars max={1} unit="" items={Object.entries(m.academic.dimensions).map(([k, v]: any) => ({ label: `${k} (n=${v.n})`, value: v.mean }))} />
          </Panel>
        ))}
      </div>

      <Panel tight title="Deployment metrics (this computer — not Android)">
        <table className="t">
          <thead><tr><th>Model</th><th className="num">Load (ms)</th><th className="num">Median TTFT (ms)</th><th className="num">Median latency (ms)</th><th className="num">Tokens/s</th><th className="num">Peak RSS (MB)</th><th className="num">File (MB)</th><th className="num">Timeouts</th><th className="num">Failures</th><th className="num">Crashes</th><th>Notes</th></tr></thead>
          <tbody>
            {s.models.map((m: any) => {
              const d = m.deployment;
              return (
                <tr key={m.experiment_model_id}>
                  <td>{m.model_name}</td><td className="num">{fmt.n(d.load_time_ms, 0)}</td><td className="num">{fmt.n(d.median_ttft_ms, 0)}</td><td className="num">{fmt.n(d.median_latency_ms, 0)}</td>
                  <td className="num">{fmt.n(d.mean_tokens_per_s)}</td><td className="num">{fmt.n(d.peak_rss_mb, 0)}</td><td className="num">{fmt.n(d.model_file_mb, 0)}</td>
                  <td className="num">{d.timeouts}</td><td className="num">{d.runtime_failures}</td><td className="num">{d.crashes}</td>
                  <td className="small muted">{[d.load_error, ...d.unavailable_metrics, d.cpu_usage_note].filter(Boolean).join(" · ")}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Panel>
      <Panel tight title="Consistency across repeated runs">
        <table className="t">
          <thead><tr><th>Model</th><th className="num">Repeated questions</th><th className="num">Same outcome</th><th className="num">Score variance</th><th className="num">Identical text</th><th className="num">Answer-format reliability</th></tr></thead>
          <tbody>
            {s.models.map((m: any) => {
              const k = m.consistency;
              return <tr key={m.experiment_model_id}><td>{m.model_name}</td><td className="num">{k.repeated_questions}</td><td className="num">{fmt.n(k.outcome_agreement, 3)}</td><td className="num">{fmt.n(k.mean_score_variance, 4)}</td><td className="num">{fmt.n(k.identical_text_rate, 3)}</td><td className="num">{fmt.n(k.format_reliability, 3)}</td></tr>;
            })}
          </tbody>
        </table>
        {s.models[0]?.consistency?.note && <div className="small muted" style={{ padding: "6px 14px" }}>{s.models[0].consistency.note}</div>}
      </Panel>
    </>
  );
}

const OUTCOMES = ["", "correct", "partially_correct", "incorrect", "unanswered", "timeout", "runtime_failure", "evaluation_failure", "pending_review"];

function Responses({ id }: { id: string }) {
  const ws = useActiveWorkspaceId();
  const { data: s } = useLoad(() => api.get(`/api/experiments/${id}${qs({ workspace_id: ws })}`), [id, ws]);
  const [f, setF] = useState<any>({ model: "", outcome: "", subject: "", needs_review: "", review_status: "", reveal_hidden: false });
  const { data: rows, error, reload } = useLoad(() => api.get(`/api/experiments/${id}/responses${qs({ ...f, workspace_id: ws })}`), [id, f, ws]);
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <Panel tight title={`Answers (${rows?.length ?? 0})`} actions={
        <div className="row inline">
          <select value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })}><option value="">All models</option>{s?.models.map((m: any) => <option key={m.experiment_model_id} value={m.experiment_model_id}>{m.model_name}</option>)}</select>
          <select value={f.outcome} onChange={(e) => setF({ ...f, outcome: e.target.value })}>{OUTCOMES.map((o) => <option key={o} value={o}>{o ? o.replace(/_/g, " ") : "All outcomes"}</option>)}</select>
          <select value={f.needs_review} onChange={(e) => setF({ ...f, needs_review: e.target.value })}><option value="">Any</option><option value="true">Needs human review</option></select>
          <select value={f.review_status} onChange={(e) => setF({ ...f, review_status: e.target.value })}>
            <option value="">All review states</option><option value="pending">Pending review</option><option value="accepted">Accepted</option>
            <option value="rejected">Rejected</option><option value="needs_correction">Needs correction</option>
          </select>
          <label className="small"><input type="checkbox" checked={f.reveal_hidden} onChange={(e) => setF({ ...f, reveal_hidden: e.target.checked })} /> reveal hidden test (audited)</label>
        </div>
      }>
        {!rows ? <Loading error={error} /> : !rows.length ? <Empty title="No answers match" /> : (
          <div className="scroll" style={{ maxHeight: 640 }}>
            <table className="t">
              <thead><tr><th>Model</th><th>Question</th><th>Subject</th><th>Split</th><th>Run</th><th>Outcome</th><th className="num">Score</th><th>Method</th><th>Real</th><th>Review</th><th className="num">Latency</th></tr></thead>
              <tbody>
                {rows.map((r: any) => (
                  <tr key={r.response_id} className="click" onClick={() => !r.hidden && setOpen(r.response_id)}>
                    <td>{r.model_name}</td><td className={r.hidden ? "muted" : ""} style={{ maxWidth: 420 }}>{r.question_text?.slice(0, 120)}</td>
                    <td>{r.subject}</td><td>{r.split}</td><td>{r.repeat + 1}</td>
                    <td><Badge v={r.outcome} /> {r.needs_human_review && <Badge v="review" tone="warn" />}</td>
                    <td className="num">{r.score ?? "—"}/{r.max_score}</td><td className="small">{r.method}</td>
                    <td>{r.real_inference ? <Badge v="real" tone="ok" /> : <Badge v="not real" tone="bad" />}</td>
                    <td><Badge v={r.review_status} />{r.needs_human_review && <Badge v="flagged" tone="warn" />}</td>
                    <td className="num">{fmt.n(r.latency_ms, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
      {open && <ResponseDetail id={open} onClose={() => (setOpen(null), reload())} />}
    </>
  );
}

function ResponseDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const ws = useActiveWorkspaceId();
  const { data: d, error, reload } = useLoad(() => api.get(`/api/responses/${id}${qs({ workspace_id: ws })}`), [id, ws]);
  const [mark, setMark] = useState({ score: "", comment: "", calibration: false });
  const [review, setReview] = useState({ status: "pending", comment: "" });
  const { busy, run } = useAction();
  useEffect(() => {
    if (d) setReview({ status: d.response.review_status || "pending", comment: d.response.review_comment || "" });
  }, [d?.response.response_id]);
  if (!d) return <Modal title="Answer" onClose={onClose}><Loading error={error} /></Modal>;
  const q = d.question || {};
  const r = d.response;
  return (
    <Modal title="Answer inspection" onClose={onClose}>
      <div className="split">
        <div>
          <h3 style={{ marginTop: 0 }}>Question ({q.marks} marks) · {q.subject} · split {d.split}</h3>
          {q.stem_context && <div className="small muted">{q.stem_context}</div>}
          <div style={{ marginBottom: 8 }}>{q.question_text}</div>
          {q.options && <div className="small">{Object.entries(q.options).map(([k, v]: any) => <div key={k}><b>{k}</b> {v}</div>)}</div>}
          <h3>Model response <span className="muted small" style={{ textTransform: "none" }}>status {r.status} · TTFT {fmt.n(r.ttft_ms, 0)} ms · {fmt.n(r.tokens_per_s)} tok/s · seed {String(r.seed)}</span></h3>
          <div className="small" style={{ marginBottom: 6 }}>
            <Badge v={r.real_inference ? "real inference" : "not real inference"} tone={r.real_inference ? "ok" : "bad"} />{" "}
            provider <b>{r.inference_provider || "—"}</b> · ctx {r.n_ctx ?? "—"} · started {r.started_at || "—"} · finished {r.finished_at || "—"}
          </div>
          {r.error && <div className="note bad small">{r.error}</div>}
          <pre className="text">{r.response_text || "(empty)"}</pre>
          <h3>Reference answer <span className="muted small" style={{ textTransform: "none" }}>{q.answer?.is_official ? "official scheme" : "reviewed draft — not an official marking scheme"}</span></h3>
          <pre className="text" style={{ maxHeight: 160 }}>{q.answer?.text || q.answer?.correct_option || q.answer?.numeric_answer}</pre>
          {q.rubric?.criteria?.length > 0 && <div className="small">{q.rubric.criteria.map((c: any) => <div key={c.id}>[{c.id}] {c.marks} · {c.description}</div>)}<div className="muted">mode: {q.rubric.mode}</div></div>}
          <details style={{ marginTop: 8 }}><summary className="small">Exact prompt sent to the model</summary><pre className="text">{r.prompt}</pre></details>
        </div>
        <div>
          <h3 style={{ marginTop: 0 }}>Evaluations</h3>
          {d.evaluations.map((ev: any) => (
            <div key={ev.id} className="panel" style={{ padding: 10, opacity: ev.is_current ? 1 : 0.55 }}>
              <div className="row small"><b>{ev.role}</b> · {ev.method} {ev.judge_model && `· ${ev.judge_model}`} <Badge v={ev.outcome} /> <span className="spacer" /> <b>{ev.score ?? "—"}/{ev.max_score}</b></div>
              {!ev.is_current && <div className="small muted">superseded</div>}
              {ev.explanation && <div className="small" style={{ marginTop: 4 }}>{ev.explanation}</div>}
              {ev.criteria?.map((c: any) => <div key={c.id} className="small muted">{c.criterion_id}: {c.awarded}/{c.max_marks} {c.comment}</div>)}
              {ev.factual_errors?.length > 0 && <div className="small err">Factual errors: {ev.factual_errors.join("; ")}</div>}
              {ev.missing_points?.length > 0 && <div className="small">Missing: {ev.missing_points.join("; ")}</div>}
              {(ev.uncertain || ev.needs_human_review) && <div className="small"><Badge v="flagged for human review" tone="warn" /> {ev.confidence !== null && `confidence ${ev.confidence}`}</div>}
              {ev.raw?.judge_disagreement !== undefined && <div className="small err">Judge disagreement {Math.round(ev.raw.judge_disagreement * 100)}% (second judge {ev.raw.second_judge_score})</div>}
              {ev.raw?.consistency_issues?.length > 0 && <div className="small muted">Validator: {ev.raw.consistency_issues.join("; ")}</div>}
            </div>
          ))}
          <h3>Human marking / adjudication</h3>
          <div className="grid2">
            <Field label={`Score (0–${q.marks})`}><input type="number" step="0.5" value={mark.score} onChange={(e) => setMark({ ...mark, score: e.target.value })} /></Field>
            <Field label="Comment"><input value={mark.comment} onChange={(e) => setMark({ ...mark, comment: e.target.value })} /></Field>
          </div>
          <label className="check small"><input type="checkbox" checked={mark.calibration} onChange={(e) => setMark({ ...mark, calibration: e.target.checked })} /> Calibration only (measures judge agreement, does not change the score)</label>
          <button className="btn primary" disabled={mark.score === "" || busy} onClick={() => run(() => api.post(`/api/responses/${id}/human-mark?workspace_id=${ws}`, { score: Number(mark.score), comment: mark.comment || null, calibration: mark.calibration }), mark.calibration ? "Calibration mark saved" : "Human mark saved — it now overrides the judge").then(reload)}>Save mark</button>
          <h3>Human review status</h3>
          <div className="note small" style={{ marginBottom: 6 }}>This records your judgement about the answer. It is stored separately from the model score and <b>does not change the score</b>.</div>
          <div className="row inline">
            <select value={review.status} onChange={(e) => setReview({ ...review, status: e.target.value })}>
              <option value="pending">Pending review</option><option value="accepted">Accepted</option>
              <option value="rejected">Rejected</option><option value="needs_correction">Needs correction</option>
            </select>
            <input placeholder="Review comment (optional)" value={review.comment} onChange={(e) => setReview({ ...review, comment: e.target.value })} style={{ flex: 1 }} />
            <button className="btn" disabled={busy} onClick={() => run(() => api.post(`/api/responses/${id}/review?workspace_id=${ws}`, { status: review.status, comment: review.comment || null }), "Human review status saved").then(reload)}>Save review status</button>
          </div>
          {r.reviewed_at && <div className="small muted">Last reviewed {r.reviewed_at}</div>}
        </div>
      </div>
    </Modal>
  );
}

function Compare({ exps, initial }: { exps: any[]; initial?: string }) {
  const ws = useActiveWorkspaceId();
  const [ids, setIds] = useState<string[]>(initial ? [initial] : []);
  const { data, error } = useLoad(() => (ids.length ? api.get(`/api/compare${qs({ experiment_ids: ids.join(","), workspace_id: ws })}`) : Promise.resolve(null)), [ids.join(","), ws]);
  return (
    <>
      <Panel title="Experiments to compare">
        <div className="row">
          {exps.map((e) => (
            <label key={e.id} className="check" style={{ margin: 0 }}>
              <input type="checkbox" checked={ids.includes(e.id)} onChange={() => setIds(ids.includes(e.id) ? ids.filter((x) => x !== e.id) : [...ids, e.id])} />{e.name}
            </label>
          ))}
        </div>
        <div className="small muted">Compare quantizations, prompts or runtime versions by selecting experiments that used the same benchmark questions.</div>
      </Panel>
      {ids.length > 0 && (!data ? <Loading error={error} /> : (
        <Panel tight title={`${data.rows.length} questions`}>
          <div className="scroll" style={{ maxHeight: 640 }}>
            <table className="t">
              <thead><tr><th>Question</th><th>Subject</th><th className="num">Marks</th>{data.columns.map((c: string) => <th key={c} className="small">{c}</th>)}</tr></thead>
              <tbody>
                {data.rows.map((r: any) => (
                  <tr key={r.question_id}>
                    <td style={{ maxWidth: 380 }} className={r.hidden ? "muted" : ""}>{r.question_text?.slice(0, 110)}</td><td>{r.subject}</td><td className="num">{r.marks}</td>
                    {data.columns.map((c: string) => {
                      const cell = r.cells[c];
                      return <td key={c}>{cell ? cell.outcomes.map((o: string, i: number) => <Fragment key={i}><Badge v={`${cell.scores[i] ?? "—"}`} tone={o === "correct" ? "ok" : o === "partially_correct" || o === "pending_review" ? "warn" : "bad"} /> </Fragment>) : <span className="muted">—</span>}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      ))}
    </>
  );
}

function Leaderboards() {
  const ws = useActiveWorkspaceId();
  const { data: boards } = useLoad(() => api.get("/api/leaderboards"));
  const [b, setB] = useState("overall");
  const { data, error } = useLoad(() => api.get(`/api/leaderboards/${b}${qs({ workspace_id: ws })}`), [b, ws]);
  return (
    <>
      <div className="row" style={{ marginBottom: 10 }}>
        {boards?.map((x: any) => <button key={x.id} className={`btn small ${b === x.id ? "primary" : ""}`} onClick={() => setB(x.id)}>{x.title}</button>)}
      </div>
      {!data ? <Loading error={error} /> : (
        <>
          <div className="note small">{data.title}: ranked by {data.metric}. {data.note} Dry-run models are never ranked.</div>
          {!data.groups.length && <Panel><Empty title="No completed experiments yet" /></Panel>}
          {data.groups.map((g: any, i: number) => (
            <Panel tight key={i} title={<>Comparable group {i + 1} <span className="muted small">· {g.benchmarks.join(", ")} · split {g.comparability.split} · {g.comparability.mode}</span></>}>
              <table className="t">
                <thead><tr><th>#</th><th>Model</th><th>Quant</th><th className="num">Value</th><th className="num">Sample (scored)</th><th className="num">Coverage</th><th>Experiment</th><th>Date</th></tr></thead>
                <tbody>
                  {g.ranked.map((e: any) => (
                    <tr key={e.experiment_id + e.model_id}><td>{e.rank}</td><td>{e.model_name}</td><td>{e.quantization}</td><td className="num"><b>{b === "fastest" ? `${fmt.n(e.value)} tok/s` : b === "explanation" ? fmt.n(e.value) : fmt.pct(e.value)}</b></td><td className="num">{e.sample_size}</td><td className="num">{fmt.pct(e.coverage_pct)}</td><td><Link to={`/results/${e.experiment_id}`}>{e.experiment_name}</Link></td><td className="small">{fmt.date(e.date)}</td></tr>
                  ))}
                  {g.unranked.map((e: any) => (
                    <tr key={"u" + e.experiment_id + e.model_id} className="muted"><td>—</td><td>{e.model_name}</td><td>{e.quantization}</td><td className="num">—</td><td className="num">{e.sample_size}</td><td /><td colSpan={2} className="small">not ranked: {e.ineligible_reason}</td></tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          ))}
        </>
      )}
    </>
  );
}

function JudgeReliability() {
  const ws = useActiveWorkspaceId();
  const { data, error } = useLoad(() => api.get(`/api/judge/agreement${qs({ workspace_id: ws })}`), [ws]);
  if (!data) return <Loading error={error} />;
  return (
    <Panel title="AI judge vs human marking">
      <div className="note small">Mark a sample of judged answers yourself (Answers &amp; marking → open an answer → tick “calibration only”). Agreement statistics are computed on those pairs. Treat the judge as an estimate until agreement is high.</div>
      {data.pairs === 0 ? <Empty title="No calibration pairs yet">{data.note}</Empty> : (
        <dl className="kv">
          <dt>Pairs</dt><dd>{data.pairs}</dd>
          <dt>Mean |difference|</dt><dd>{fmt.n(data.mean_abs_diff_fraction * 100)}% of max marks</dd>
          <dt>Exact score agreement</dt><dd>{fmt.pct(data.exact_score_agreement * 100)}</dd>
          <dt>Within one mark</dt><dd>{fmt.pct(data.within_one_mark * 100)}</dd>
          <dt>Pearson r</dt><dd>{fmt.n(data.pearson_r, 3)}</dd>
          <dt>Cohen's κ (outcome)</dt><dd>{fmt.n(data.outcome_kappa, 3)}</dd>
          <dt>Large disagreements</dt><dd>{data.large_disagreements} (&gt; 25% of marks)</dd>
          <dt>Judges</dt><dd>{data.judges.join(", ")}</dd>
        </dl>
      )}
    </Panel>
  );
}
