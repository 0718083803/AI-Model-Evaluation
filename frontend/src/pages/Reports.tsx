import { useEffect, useState } from "react";
import { api, qs } from "../api";
import { Empty, Loading, PageHead, Panel, useLoad } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

const DATASET_FORMATS = ["csv", "json", "jsonl", "xlsx", "md", "html", "pdf"];

export default function Reports() {
  const ws = useActiveWorkspaceId();
  const { data: experiments } = useLoad(() => api.get(`/api/experiments${qs({ workspace_id: ws })}`), [ws]);
  const { data: datasets } = useLoad(() => api.get(`/api/datasets${qs({ workspace_id: ws })}`), [ws]);
  const [id, setId] = useState("");
  const [reveal, setReveal] = useState(false);
  const [fmt, setFmt] = useState("md");
  const exp = (experiments || []).find((e: any) => e.id === id);
  const preview = useLoad(
    () => (id && exp?.kind === "dataset" && fmt === "md"
      ? api.get(`/api/experiments/${id}/export.md${qs({ include_hidden: reveal, workspace_id: ws })}`)
      : Promise.resolve(null)),
    [id, fmt, reveal, exp?.kind, ws],
  );

  useEffect(() => {
    if (!id && experiments?.length) setId(experiments[0].id);
  }, [experiments, id]);

  return (
    <>
      <PageHead
        title="Reports"
        desc="Reports separate measured facts (stored responses, scores, timings, failures) from interpretation and limitations. Blind identities are exported only when explicitly revealed, and that action is audited."
      />
      <div className="split">
        <Panel title="Experiment report">
          <label className="f"><span>Experiment</span>
            <select value={id} onChange={(e) => setId(e.target.value)}>
              <option value="">Choose…</option>
              {(experiments || []).map((e: any) => <option key={e.id} value={e.id}>{e.name} ({e.kind})</option>)}
            </select>
          </label>
          {!experiments ? <Loading /> : !experiments.length ? <Empty title="No experiments" /> : exp && (
            <>
              <label className="f"><span>Format</span>
                <select value={fmt} onChange={(e) => setFmt(e.target.value)}>
                  {(exp.kind === "dataset" ? DATASET_FORMATS : ["csv", "json", "html"]).map((f) => <option key={f}>{f}</option>)}
                </select>
              </label>
              {exp.kind === "dataset" && (
                <div className="check"><input type="checkbox" checked={reveal} onChange={(e) => setReveal(e.target.checked)} /><span>Include real model identities (blind mode only; audited)</span></div>
              )}
              <div className="row">
                <a className="btn primary" href={`/api/experiments/${id}/export.${fmt}${qs({ include_hidden: reveal, workspace_id: ws })}`}>Download {fmt.toUpperCase()}</a>
                <a className="btn" href={`/experiments/${id}`}>Open evidence</a>
                {exp.kind === "benchmark" && <a className="btn" href={`/results/${id}`}>Open results</a>}
              </div>
              <div className="note" style={{ marginTop: 12 }}>
                Dataset reports include the frozen dataset version, schema, split, model/provider snapshots, generation settings, evaluator configuration, coverage, failures, unscored items, classification metrics, per-record evidence, human review status, limitations and reproducibility notes.
              </div>
            </>
          )}
          <h3>Dataset exports</h3>
          {!datasets ? <Loading /> : !datasets.length ? <div className="muted small">No datasets.</div> : (
            <table className="t">
              <tbody>
                {datasets.map((d: any) => d.latest_version && (
                  <tr key={d.id}>
                    <td>{d.name} <span className="small muted">v{d.latest_version.version} · {d.latest_version.record_count} records</span></td>
                    <td className="row">
                      {["csv", "json", "jsonl", "xlsx"].map((f) => <a key={f} className="btn small" href={`/api/dataset-versions/${d.latest_version.id}/export.${f}${qs({ workspace_id: ws })}`}>{f.toUpperCase()}</a>)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
        <Panel title="Report preview" actions={<span className="small muted">{preview.error ? "" : exp?.kind === "dataset" ? "Markdown" : "Choose a dataset experiment to preview"}</span>}>
          {!exp ? <Empty title="Choose an experiment" /> : exp.kind !== "dataset" ? <Empty title="Preview is available for dataset experiments">Benchmark experiments export CSV/JSON/HTML from Results.</Empty> : !preview.data && preview.loading ? <Loading /> : (
            <pre className="text" style={{ maxHeight: 640 }}>{preview.data || preview.error || ""}</pre>
          )}
        </Panel>
      </div>
    </>
  );
}
