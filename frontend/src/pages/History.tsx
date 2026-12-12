import { Link } from "react-router-dom";
import { api, qs } from "../api";
import { Badge, Empty, Loading, PageHead, Panel, fmt, useAction, useLoad } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

export default function History() {
  const ws = useActiveWorkspaceId();
  const { data, error, reload } = useLoad(() => api.get(`/api/experiments${qs({ workspace_id: ws })}`), [ws]);
  const { data: audit } = useLoad(() => api.get("/api/audit?limit=60"));
  const { busy, run } = useAction();
  return (
    <>
      <PageHead title="Experiment History" desc="Every experiment keeps its complete frozen configuration (models with checksums, benchmark versions, prompt text, generation settings, judge and scoring weights), so it can be reopened, compared or repeated later." />
      <Panel tight title={`Experiments (${data?.length ?? 0})`}>
        {!data ? <Loading error={error} /> : !data.length ? <Empty title="No experiments yet" /> : (
          <table className="t">
            <thead><tr><th>Name</th><th>Status</th><th>Models</th><th>Mode</th><th>Split</th><th className="num">Runs</th><th>Prompt</th><th>Judge</th><th>Created</th><th>Finished</th><th /></tr></thead>
            <tbody>
              {data.map((e: any) => (
                <tr key={e.id}>
                  <td><Link to={e.kind === "dataset" ? `/experiments/${e.id}` : `/results/${e.id}`}>{e.name}</Link><div className="mono muted">{e.id}</div></td>
                  <td><Badge v={e.status} /></td>
                  <td className="small">{e.models.map((m: any) => m.name).join(", ")}</td>
                  <td className="small">{e.mode}</td><td>{e.split}</td><td className="num">{e.repeats}</td>
                  <td className="small">{e.prompt_template}</td><td className="small">{e.judge || "human"}</td>
                  <td className="small">{fmt.date(e.created_at)}</td><td className="small">{fmt.date(e.finished_at)}</td>
                  <td>{!["running", "queued", "completed"].includes(e.status) && <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/experiments/${e.id}/start?workspace_id=${ws}`), "Resumed").then(reload)}>Resume</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
      <Panel tight title="Audit trail (recent)">
        {!audit ? <Loading /> : (
          <div className="scroll" style={{ maxHeight: 360 }}>
            <table className="t">
              <tbody>
                {audit.map((a: any) => (
                  <tr key={a.id}><td className="small">{fmt.date(a.created_at)}</td><td className="mono">{a.action}</td><td className="mono muted">{a.entity_id}</td><td className="small muted">{JSON.stringify(a.details).slice(0, 160)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </>
  );
}
