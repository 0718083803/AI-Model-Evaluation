import { useMemo } from "react";
import { api, qs } from "../api";
import { Badge, Bars, Empty, Loading, PageHead, Panel, fmt, useLoad } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

export default function Analytics() {
  const ws = useActiveWorkspaceId();
  const overview = useLoad(
    () => (ws ? api.get(`/api/workspaces/${ws}/analytics`) : api.get("/api/platform/overview")),
    [ws],
  );
  const datasets = useLoad(() => api.get(`/api/datasets${qs({ workspace_id: ws })}`), [ws]);

  const a = overview.data;
  const taskBars = useMemo(() => Object.entries(a?.datasets?.by_task || {}).map(([label, value]: any) => ({ label, value })), [a]);
  const statusBars = useMemo(() => Object.entries(a?.experiments?.by_status || {}).map(([label, value]: any) => ({ label, value })), [a]);
  const splitBars = useMemo(() => {
    const out: Record<string, number> = {};
    for (const d of datasets.data || []) {
      for (const [k, v] of Object.entries(d.latest_version?.stats?.splits || {})) out[k] = (out[k] || 0) + Number(v || 0);
    }
    return Object.entries(out).map(([label, value]) => ({ label, value }));
  }, [datasets.data]);

  return (
    <>
      <PageHead title="Analytics" desc="Every figure below is computed from stored records in this workspace. Counts, sample sizes and unavailable metrics are shown explicitly; nothing is estimated or invented." />
      {!a ? <Loading error={overview.error} /> : (
        <>
          <div className="stats">
            <div className="stat"><div className="k">Workspace</div><div className="v" style={{ fontSize: 16 }}>{a.workspace?.name}</div><div className="s">{a.workspace?.kind}</div></div>
            <div className="stat"><div className="k">Datasets</div><div className="v">{a.datasets?.total ?? 0}</div><div className="s">{a.datasets?.records ?? 0} records stored</div></div>
            <div className="stat"><div className="k">Experiments</div><div className="v">{a.experiments?.total ?? 0}</div><div className="s">{a.experiments?.completed ?? 0} completed</div></div>
            <div className="stat"><div className="k">Responses</div><div className="v">{a.experiments?.responses ?? 0}</div><div className="s">from completed experiments</div></div>
          </div>
          <div className="grid3">
            <Panel title="Datasets by task"><Bars items={taskBars} max={Math.max(1, ...taskBars.map((x) => x.value))} unit="" /></Panel>
            <Panel title="Experiments by status"><Bars items={statusBars} max={Math.max(1, ...statusBars.map((x) => x.value))} unit="" /></Panel>
            <Panel title="Records by split (latest versions)"><Bars items={splitBars} max={Math.max(1, ...splitBars.map((x) => x.value))} unit="" /></Panel>
          </div>
          <Panel tight title="Datasets">
            {!datasets.data ? <Loading error={datasets.error} /> : !datasets.data.length ? <Empty title="No datasets" /> : (
              <table className="t">
                <thead><tr><th>Dataset</th><th>Task</th><th>Version</th><th className="num">Records</th><th>Categories</th><th>Difficulty</th><th>Missing references</th></tr></thead>
                <tbody>
                  {datasets.data.map((d: any) => (
                    <tr key={d.id}>
                      <td>{d.name}</td><td><Badge v={d.task_type} tone="info" /></td>
                      <td>{d.latest_version ? `v${d.latest_version.version}` : "—"}</td>
                      <td className="num">{d.latest_version?.record_count ?? 0}</td>
                      <td className="small">{Object.keys(d.latest_version?.computed_stats?.categories || {}).slice(0, 6).join(", ") || "—"}</td>
                      <td className="small">{Object.keys(d.latest_version?.computed_stats?.difficulty || {}).join(", ") || "—"}</td>
                      <td className="num">{d.latest_version?.computed_stats?.missing_reference ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
          <Panel title="Recent experiments">
            {!a.recent?.length ? <Empty title="No experiments yet" /> : (
              <table className="t">
                <thead><tr><th>Name</th><th>Task</th><th>Status</th><th>Created</th></tr></thead>
                <tbody>{a.recent.map((e: any) => <tr key={e.id}><td>{e.name}</td><td className="small">{e.task_type || "—"}</td><td><Badge v={e.status} /></td><td className="small">{fmt.date(e.created_at)}</td></tr>)}</tbody>
              </table>
            )}
          </Panel>
          <div className="note">Latency, token throughput and peak RAM are reported per experiment only when the runtime supplies them. CPU utilisation and GPU/VRAM are marked unavailable in model deployment metrics rather than estimated.</div>
        </>
      )}
    </>
  );
}
