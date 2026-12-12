import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, Empty, Field, Loading, Modal, PageHead, Panel, fmt, useAction, useLoad, useToast } from "../components/ui";
import { notifyWorkspacesChanged, setActiveWorkspace, useActiveWorkspaceId } from "../workspace";

export default function Workspaces() {
  const { data, error, reload } = useLoad(() => api.get("/api/workspaces?include_archived=1"));
  const { busy, run } = useAction();
  const toast = useToast();
  const active = useActiveWorkspaceId();
  const [form, setForm] = useState({ name: "", description: "", kind: "general" });
  const [editing, setEditing] = useState<any>(null);

  useEffect(() => {
    if (!data?.length || active) return;
    const def = data.find((w: any) => w.is_default) || data[0];
    setActiveWorkspace(def.id);
  }, [data, active]);

  const create = () =>
    run(() => api.post("/api/workspaces", { ...form, name: form.name.trim() }), "Workspace created").then((r) => {
      if (r) {
        setForm({ name: "", description: "", kind: "general" });
        setActiveWorkspace(r.id);
        notifyWorkspacesChanged();
        reload();
      }
    });

  return (
    <>
      <PageHead
        title="Workspaces"
        desc="Each workspace has its own datasets, experiments, reviews and analytics. The default education workspace keeps all pre-existing educational material. Archiving hides a workspace without deleting it; deletion is refused while it still contains data."
      />
      <div className="split">
        <Panel tight title={`Workspaces (${data?.length ?? 0})`}>
          {!data ? <Loading error={error} /> : !data.length ? <Empty title="No workspaces" /> : (
            <table className="t">
              <thead><tr><th>Name</th><th>Type</th><th className="num">Datasets</th><th className="num">Experiments</th><th>Created</th><th /></tr></thead>
              <tbody>
                {data.map((w: any) => (
                  <tr key={w.id} className={w.id === active ? "sel" : ""}>
                    <td>
                      <b>{w.name}</b> {w.archived_at && <Badge v="archived" tone="warn" />}
                      <div className="mono muted">{w.slug} · {w.id}</div>
                      {w.description && <div className="small muted">{w.description}</div>}
                    </td>
                    <td><Badge v={w.kind} tone={w.kind === "education" ? "info" : ""} /></td>
                    <td className="num">{w.counts?.datasets ?? 0}</td>
                    <td className="num">{w.counts?.experiments ?? 0}</td>
                    <td className="small">{fmt.date(w.created_at)}</td>
                    <td>
                      <div className="row">
                        <button className="btn small" disabled={busy || w.id === active || !!w.archived_at} onClick={() => setActiveWorkspace(w.id)}>Use</button>
                        <button className="btn small" disabled={busy} onClick={() => setEditing(w)}>Edit</button>
                        <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/workspaces/${w.id}/duplicate`, { include_datasets: true }), "Workspace duplicated").then(() => (reload(), notifyWorkspacesChanged()))}>Duplicate</button>
                        {!w.is_default && !w.archived_at && (
                          <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/workspaces/${w.id}/archive`), "Workspace archived").then(() => (reload(), notifyWorkspacesChanged()))}>Archive</button>
                        )}
                        {!w.is_default && !w.archived_at && (
                          <button className="btn small danger" disabled={busy} onClick={() => {
                            if (confirm(`Delete workspace "${w.name}"? Only empty workspaces can be deleted.`)) {
                              run(() => api.del(`/api/workspaces/${w.id}`), "Workspace deleted").then(() => (reload(), notifyWorkspacesChanged()));
                            }
                          }}>Delete</button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
        <Panel title="Create a workspace" actions={active === "" ? undefined : <span className="small muted">Active: {data?.find((w: any) => w.id === active)?.name}</span>}>
          <Field label="Name"><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. Computer Science benchmark" /></Field>
          <Field label="Description"><textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          <Field label="Type" hint="Education workspaces keep specialised educational tools in the sidebar; general workspaces use the universal evaluator.">
            <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
              <option value="general">General evaluation</option>
              <option value="education">Education</option>
            </select>
          </Field>
          <button className="btn primary" disabled={busy || !form.name.trim()} onClick={create}>Create workspace</button>
          <div className="note" style={{ marginTop: 12 }}>
            Documents, benchmark suites and results created before this upgrade belong to the default education workspace. They are untouched and remain available through the specialised education tools.
          </div>
          {data && active && (
            <button className="btn" onClick={() => toast(`Active workspace: ${data.find((w: any) => w.id === active)?.name || active}`)}>Check active workspace</button>
          )}
        </Panel>
      </div>
      {editing && <WorkspaceEditor value={editing} onClose={() => setEditing(null)} onSaved={() => (reload(), notifyWorkspacesChanged())} />}
    </>
  );
}

function WorkspaceEditor({ value, onClose, onSaved }: { value: any; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ name: value.name, description: value.description || "" });
  const { busy, run } = useAction();
  return (
    <Modal title={`Edit ${value.name}`} onClose={onClose} footer={
      <button className="btn primary" disabled={!f.name.trim() || busy} onClick={() => run(() => api.patch(`/api/workspaces/${value.id}`, { name: f.name.trim(), description: f.description }), "Workspace updated").then((r) => r && (onSaved(), onClose()))}>Save</button>
    }>
      <Field label="Name"><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
      <Field label="Description"><textarea value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
    </Modal>
  );
}
