import { useEffect, useState } from "react";
import { api, qs } from "../api";
import { Badge, Empty, Loading, PageHead, Panel, fmt, useLoad } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

export default function Comparisons() {
  const ws = useActiveWorkspaceId();
  const { data: experiments } = useLoad(() => api.get(`/api/experiments${qs({ workspace_id: ws, kind: "dataset" })}`), [ws]);
  const [id, setId] = useState("");
  const [reveal, setReveal] = useState(false);
  const { data, error, loading } = useLoad(
    () => (id ? api.get(`/api/experiments/${id}/comparison${qs({ reveal_hidden: reveal, workspace_id: ws })}`) : Promise.resolve(null)),
    [id, reveal, ws],
  );

  useEffect(() => {
    if (!id && experiments?.length) setId(experiments[0].id);
  }, [experiments, id]);

  return (
    <>
      <PageHead title="Comparisons" desc="Record-by-record comparison of every model in one dataset experiment. Wins are descriptive counts on this frozen version; unscored cells and ties are never counted as wins.">
        <select value={id} onChange={(e) => setId(e.target.value)} style={{ width: 320 }}>
          <option value="">Choose an experiment…</option>
          {(experiments || []).map((e: any) => <option key={e.id} value={e.id}>{e.name}</option>)}
        </select>
        {data?.experiment?.blind && <button className="btn" onClick={() => setReveal(!reveal)}>{reveal ? "Hide identities (audited)" : "Reveal identities (audited)"}</button>}
      </PageHead>
      {!experiments ? <Loading /> : !experiments.length ? <Empty title="No dataset experiments yet">Create one in Experiments.</Empty> : !id ? <Empty title="Choose an experiment" /> : loading ? <Loading error={error} /> : !data ? <Loading error={error} /> : (
        <>
          <Panel title="Cell wins" actions={<span className="small muted">{data.rows.length} records · {data.ties} ties</span>}>
            <table className="t">
              <thead><tr><th>Model</th><th className="num">Wins</th></tr></thead>
              <tbody>{Object.entries(data.wins || {}).sort((a: any, b: any) => b[1] - a[1]).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="num">{v}</td></tr>)}</tbody>
            </table>
            <div className="note" style={{ marginTop: 10 }}>{data.note}</div>
          </Panel>
          <Panel tight title="Responses side by side">
            <div className="scroll">
              <table className="t">
                <thead>
                  <tr>
                    <th>Record</th>
                    {(data.columns || []).map((c: string) => <th key={c}>{c}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((r: any) => (
                    <tr key={r.record_id}>
                      <td style={{ minWidth: 220 }}>
                        <b>{r.external_id || r.record_id}</b>
                        <div className="small muted">{r.category} · {r.difficulty} · {r.split || "unassigned"}</div>
                        <div className="small" style={{ maxWidth: 260 }}>{String(r.input?.prompt || r.input?.question || JSON.stringify(r.input || {})).slice(0, 130)}</div>
                      </td>
                      {(data.columns || []).map((c: string) => {
                        const cell = r.cells[c];
                        if (!cell) return <td key={c} className="muted small">not run</td>;
                        return (
                          <td key={c} style={{ minWidth: 220 }}>
                            {Object.entries(cell).map(([rep, x]: any) => (
                              <div key={rep} style={{ marginBottom: 6 }}>
                                <Badge v={x.outcome} /> <span className="small">{x.score === null ? "unscored" : `${fmt.n(x.score)}/${fmt.n(x.max_score)}`}</span>
                                <div className="small muted">{rep} · {fmt.n(x.latency_ms)} ms · reviewed {x.review_status}</div>
                                <div className="small" style={{ maxWidth: 300 }}>{(x.response_text || "").slice(0, 120)}</div>
                              </div>
                            ))}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      )}
    </>
  );
}
