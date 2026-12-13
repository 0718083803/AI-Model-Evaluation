import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, qs } from "../api";
import { Badge, Empty, Loading, Modal, PageHead, Panel, fmt, useAction, useLoad } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

const FORMATS = ["csv", "json", "jsonl", "xlsx", "md", "html", "pdf"];

export default function ExperimentDetail() {
  const { id = "" } = useParams();
  const ws = useActiveWorkspaceId();
  const [reveal, setReveal] = useState(false);
  const [outcome, setOutcome] = useState("");
  const [model, setModel] = useState("");
  const [selected, setSelected] = useState<any>(null);
  const [detail, setDetail] = useState<any>(null);
  const { busy, run } = useAction();
  const summary = useLoad(() => api.get(`/api/experiments/${id}${qs({ reveal_hidden: reveal, workspace_id: ws })}`), [id, reveal, ws]);
  const rows = useLoad(
    () => api.get(`/api/experiments/${id}/responses${qs({ reveal_hidden: reveal, outcome, model, workspace_id: ws })}`),
    [id, reveal, outcome, model, ws],
  );

  const inspect = (r: any) =>
    run(() => api.get(`/api/responses/${r.response_id}${qs({ reveal_hidden: reveal, workspace_id: ws })}`)).then((d) => d && (setDetail(d), setSelected(r)));

  const s = summary.data;

  return (
    <>
      <PageHead
        title={s?.experiment?.name || "Experiment"}
        desc={s ? <>
          Dataset {s.dataset?.name} v{s.dataset?.version} · task {s.experiment.task_type} · split {s.experiment.split} · status <Badge v={s.experiment.status} />
        </> : "Loading experiment evidence…"}
        children={<>
          <Link className="btn" to="/experiments">All experiments</Link>
          {["running", "queued"].includes(s?.experiment?.status) && (
            <button className="btn danger" disabled={busy} onClick={() => run(() => api.post(`/api/experiments/${id}/cancel?workspace_id=${ws}`), "Cancellation requested — completed responses are kept").then(() => summary.reload())}>Pause / cancel</button>
          )}
          {["cancelled", "interrupted", "failed", "completed_with_failures", "draft"].includes(s?.experiment?.status) && (
            <button className="btn primary" disabled={busy} onClick={() => run(() => api.post(`/api/experiments/${id}/start?workspace_id=${ws}`), "Experiment resumed").then(() => summary.reload())}>Resume</button>
          )}
          <button className="btn" disabled={busy} onClick={() => run(() => api.post(`/api/experiments/${id}/rejudge?workspace_id=${ws}`, { outcomes: [] }), "Re-evaluation queued").then(() => summary.reload())}>Re-evaluate stored responses</button>
          {s?.experiment?.blind && <button className="btn" onClick={() => setReveal(!reveal)}>{reveal ? "Hide identities again" : "Reveal identities (audited)"}</button>}
        </>}
      />
      {!s ? <Loading error={summary.error} /> : (
        <>
          <div className="stats">
            <div className="stat"><div className="k">Response rows</div><div className="v">{s.n_response_rows ?? s.n_rows}</div><div className="s">one per model × record × repeat</div></div>
            <div className="stat"><div className="k">Question rows</div><div className="v">{s.n_question_rows ?? "—"}</div><div className="s">distinct dataset records answered</div></div>
            <div className="stat"><div className="k">Models</div><div className="v">{s.models.length}</div><div className="s">same prompts/settings</div></div>
            <div className="stat"><div className="k">Real inference</div><div className="v">{s.models.reduce((a: number, m: any) => a + (m.academic.real_inference_responses || 0), 0)}</div><div className="s">responses from real runtimes</div></div>
          </div>

          <Panel tight title="Model comparison">
            <table className="t">
              <thead>
                <tr><th>Model</th><th>Runtime</th><th className="num">Scored</th><th className="num">Coverage</th><th className="num">Score</th><th className="num">Failures</th><th className="num">Unscored</th><th className="num">Median latency</th><th className="num">Tokens/s</th><th className="num">Peak RAM</th><th>Human review</th></tr>
              </thead>
              <tbody>
                {s.models.map((m: any) => (
                  <tr key={m.experiment_model_id}>
                    <td><b>{m.model_name}</b><div className="small muted">{m.blind_label}{m.is_dry_run ? " · dry-run (not model performance)" : ""}</div></td>
                    <td className="small">{m.runtime || "—"}<div className="muted">{m.quantization || ""}</div></td>
                    <td className="num">{m.academic.n_scored}/{m.academic.n_responses}</td>
                    <td className="num">{fmt.pct(m.academic.coverage_pct)}</td>
                    <td className="num">{m.academic.score_pct === null ? "—" : `${fmt.n(m.academic.score_pct)}%`}<div className="small muted">{fmt.n(m.academic.marks_awarded)}/{fmt.n(m.academic.marks_available)}</div></td>
                    <td className="num">{m.deployment.runtime_failures + m.deployment.timeouts}</td>
                    <td className="num">{m.academic.unscored}</td>
                    <td className="num">{fmt.n(m.deployment.median_latency_ms)} ms</td>
                    <td className="num">{fmt.n(m.deployment.mean_tokens_per_s)}</td>
                    <td className="num">{fmt.n(m.deployment.peak_rss_mb)} MB</td>
                    <td className="small">{Object.entries(m.reviews || {}).map(([k, v]) => `${k}: ${v}`).join(", ") || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>

          <div className="grid2">
            <Panel title="By category">
              {s.models.map((m: any) => (
                <div key={m.experiment_model_id} style={{ marginBottom: 10 }}>
                  <div className="small"><b>{m.model_name}</b></div>
                  <table className="t"><tbody>{Object.entries(m.by_category || {}).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="num">{v.score_pct === null ? "—" : `${fmt.n(v.score_pct)}%`}</td><td className="num small muted">{v.n_scored}/{v.n}</td></tr>)}</tbody></table>
                </div>
              ))}
            </Panel>
            <Panel title="By difficulty">
              {s.models.map((m: any) => (
                <div key={m.experiment_model_id} style={{ marginBottom: 10 }}>
                  <div className="small"><b>{m.model_name}</b></div>
                  <table className="t"><tbody>{Object.entries(m.by_difficulty || {}).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="num">{v.score_pct === null ? "—" : `${fmt.n(v.score_pct)}%`}</td><td className="num small muted">{v.n_scored}/{v.n}</td></tr>)}</tbody></table>
                </div>
              ))}
            </Panel>
          </div>

          <Panel title="Classification metrics (descriptive for this sample)" >
            {s.models.filter((m: any) => m.classification).length === 0 ? <Empty title="No classification metrics">Select the classification evaluator to see accuracy, per-label precision/recall/F1 and a confusion matrix.</Empty> : s.models.map((m: any) => m.classification && (
              <div key={m.experiment_model_id} style={{ marginBottom: 14 }}>
                <b>{m.model_name}</b> — accuracy {fmt.n(m.classification.accuracy)}, macro F1 {fmt.n(m.classification.macro_f1)}, weighted F1 {fmt.n(m.classification.weighted_f1)} (n={m.classification.n})
                <table className="t" style={{ marginTop: 6 }}>
                  <thead><tr><th>Label</th><th className="num">Precision</th><th className="num">Recall</th><th className="num">F1</th><th className="num">Support</th></tr></thead>
                  <tbody>{Object.entries(m.classification.per_label).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="num">{fmt.n(v.precision, 3)}</td><td className="num">{fmt.n(v.recall, 3)}</td><td className="num">{fmt.n(v.f1, 3)}</td><td className="num">{v.support}</td></tr>)}</tbody>
                </table>
              </div>
            ))}
          </Panel>

          <Panel tight title={`Responses (${rows.data?.length ?? 0})`} actions={<>
            <select value={model} onChange={(e) => setModel(e.target.value)} style={{ width: 200 }}>
              <option value="">All models</option>
              {(s.models || []).map((m: any) => <option key={m.experiment_model_id} value={m.experiment_model_id}>{m.model_name}</option>)}
            </select>
            <select value={outcome} onChange={(e) => setOutcome(e.target.value)} style={{ width: 170 }}>
              <option value="">All outcomes</option>
              {["correct", "partially_correct", "incorrect", "skipped", "pending_review", "evaluation_failure", "timeout", "runtime_failure", "unanswered"].map((o) => <option key={o}>{o}</option>)}
            </select>
          </>}>
            {!rows.data ? <Loading error={rows.error} /> : !rows.data.length ? <Empty title="No responses yet" /> : (
              <div className="scroll">
                <table className="t">
                  <thead><tr><th>Model</th><th>Record</th><th>Split</th><th>Status</th><th>Outcome</th><th className="num">Score</th><th>Method</th><th className="num">Latency</th><th>Real</th><th>Review</th><th /></tr></thead>
                  <tbody>
                    {rows.data.map((r: any) => (
                      <tr key={r.response_id}>
                        <td className="small">{r.model_name}</td>
                        <td className="mono small">{r.external_id || r.record_id}<div className="muted">{r.category} · {r.difficulty}</div></td>
                        <td>{r.split ? <Badge v={r.split} /> : "—"}</td>
                        <td><Badge v={r.response_status} /></td>
                        <td><Badge v={r.outcome} /></td>
                        <td className="num">{r.score === null ? "—" : `${fmt.n(r.score)}/${fmt.n(r.max_score)}`}</td>
                        <td className="small">{r.method || "—"}</td>
                        <td className="num">{fmt.n(r.latency_ms)} ms</td>
                        <td>{r.real_inference ? <Badge v="real" tone="ok" /> : <Badge v="dry-run or failed" tone="warn" />}</td>
                        <td><Badge v={r.review_status} /></td>
                        <td><button className="btn small" disabled={busy} onClick={() => inspect(r)}>Inspect</button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <Panel title="Reproducibility and exports" actions={<div className="row">{FORMATS.map((f) => <a key={f} className="btn small" href={`/api/experiments/${id}/export.${f}${qs({ include_hidden: reveal, workspace_id: ws })}`}>{f.toUpperCase()}</a>)}</div>}>
            <div className="note">{s.notes?.join(" ")}</div>
            <pre className="text" style={{ maxHeight: 260 }}>{JSON.stringify({ experiment: s.experiment.config, dataset: s.dataset, models: s.models.map((m: any) => ({ name: m.model_name, runtime: m.runtime, quantization: m.quantization, parameter_count: m.parameter_count })) }, null, 2)}</pre>
            <div className="small muted" style={{ marginTop: 6 }}>Exports include only stored measurements. Blind identity export requires the reveal toggle and is audited. PDF/XLSX exports require the optional reportlab/openpyxl packages.</div>
          </Panel>
        </>
      )}

      {selected && detail && (
        <Modal title={`Response ${selected.response_id}`} onClose={() => { setSelected(null); setDetail(null); }}>
          <div className="small muted" style={{ marginBottom: 8 }}>{selected.model_name} · {selected.external_id || selected.record_id} · outcome {selected.outcome} · score {fmt.n(selected.score)}/{fmt.n(selected.max_score)}</div>
          <h3>Input</h3>
          <pre className="text">{JSON.stringify(detail.input ?? detail.record?.input ?? {}, null, 2)}</pre>
          <h3>Reference</h3>
          <pre className="text">{JSON.stringify(detail.reference ?? detail.record?.reference ?? {}, null, 2)}</pre>
          <h3>Prompt sent</h3>
          <pre className="text">{detail.response.prompt}</pre>
          <h3>Model output</h3>
          <pre className="text">{detail.response.response_text ?? "(none)"}</pre>
          <h3>Evaluations</h3>
          {detail.evaluations.map((ev: any) => (
            <div key={ev.id} className="note" style={{ marginBottom: 6 }}>
              <b>{ev.role} · {ev.method}</b> — {ev.outcome} · {fmt.n(ev.score)}/{fmt.n(ev.max_score)} · confidence {fmt.n(ev.confidence)}<br />
              <span className="small">{ev.explanation}</span>
              {ev.raw && <pre className="text" style={{ marginTop: 6, maxHeight: 180 }}>{JSON.stringify(ev.raw, null, 2)}</pre>}
            </div>
          ))}
        </Modal>
      )}
    </>
  );
}
