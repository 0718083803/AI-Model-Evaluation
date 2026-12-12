import { useState } from "react";
import { api, qs } from "../api";
import { Badge, Empty, Field, Loading, Modal, PageHead, Panel, fmt, useAction, useLoad } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

export default function BenchmarkStudio() {
  const ws = useActiveWorkspaceId();
  const { data: suites, error, reload } = useLoad(() => api.get(`/api/benchmarks${qs({ workspace_id: ws })}`), [ws]);
  const [vid, setVid] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHead title="Benchmark Studio" desc="Group approved questions into versioned suites with reproducible dev / validation / hidden-test splits. Publishing freezes a version — question text, answer keys and rubrics are snapshotted, so later edits never change historical results.">
        <button className="btn primary" onClick={() => setCreating(true)}>New benchmark</button>
      </PageHead>
      <div className="split">
        <Panel tight title="Benchmark suites">
          {!suites ? <Loading error={error} /> : !suites.length ? <Empty title="No benchmarks yet">Examples: ZIMSEC Biology, Mathematics Reasoning, Educational Explanation, Study Tutor Behaviour.</Empty> : (
            <table className="t">
              <thead><tr><th>Suite</th><th>Version</th><th>Status</th><th>Purpose</th><th className="num">Questions</th><th>Published</th></tr></thead>
              <tbody>
                {suites.flatMap((s: any) => s.versions.map((v: any) => (
                  <tr key={v.id} className={`click ${vid === v.id ? "sel" : ""}`} onClick={() => setVid(v.id)}>
                    <td>{s.name}<div className="muted small">{s.description}</div></td>
                    <td>v{v.version}</td><td><Badge v={v.status} /></td><td className="small">{v.purpose}</td>
                    <td className="num">{v.n_items}</td><td className="small">{fmt.date(v.published_at)}</td>
                  </tr>
                )))}
              </tbody>
            </table>
          )}
        </Panel>
        <div>{vid ? <VersionDetail key={vid} id={vid} onChange={reload} onSelect={setVid} /> : <Panel><Empty title="Select a benchmark version" /></Panel>}</div>
      </div>
      {creating && <CreateSuite onClose={(id) => { setCreating(false); reload(); if (id) setVid(id); }} />}
    </>
  );
}

function CreateSuite({ onClose }: { onClose: (versionId?: string) => void }) {
  const ws = useActiveWorkspaceId();
  const [f, setF] = useState({ name: "", description: "", purpose: "formal" });
  const { busy, run } = useAction();
  return (
    <Modal title="New benchmark suite" onClose={() => onClose()} footer={
      <button className="btn primary" disabled={!f.name || busy} onClick={() => run(() => api.post("/api/benchmarks", { ...f, workspace_id: ws })).then((r) => r && onClose(r.versions[0].id))}>Create</button>
    }>
      <Field label="Name"><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="ZIMSEC Biology Benchmark" /></Field>
      <Field label="Description"><textarea value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
      <Field label="Purpose" hint="Formal benchmarks accept APPROVED questions only and are used for model comparison. Exploratory ones may include questions still under review; their results are labelled exploratory.">
        <select value={f.purpose} onChange={(e) => setF({ ...f, purpose: e.target.value })}><option value="formal">Formal comparison</option><option value="exploratory">Exploratory</option></select>
      </Field>
    </Modal>
  );
}

function VersionDetail({ id, onChange, onSelect }: { id: string; onChange: () => void; onSelect: (id: string) => void }) {
  const ws = useActiveWorkspaceId();
  const [reveal, setReveal] = useState(false);
  const { data: v, error, reload } = useLoad(() => api.get(`/api/benchmarks/versions/${id}${qs({ reveal_hidden: reveal, workspace_id: ws })}`), [id, reveal, ws]);
  const [adding, setAdding] = useState(false);
  const [split, setSplit] = useState({ seed: 1234, dev: 0.2, validation: 0.2, test: 0.6 });
  const { busy, run } = useAction();
  if (!v) return <Loading error={error} />;
  const draft = v.status === "draft";
  const counts = v.items.reduce((a: any, i: any) => ((a[i.split || "unassigned"] = (a[i.split || "unassigned"] || 0) + 1), a), {});
  const refresh = () => (reload(), onChange());
  return (
    <>
      <Panel title={<>{v.suite.name} v{v.version} <Badge v={v.status} /></>} actions={
        <>
          {draft && <button className="btn small" onClick={() => setAdding(true)}>Add questions</button>}
          {draft && <button className="btn small primary" disabled={busy} onClick={() => run(() => api.post(`/api/benchmarks/versions/${id}/publish?workspace_id=${ws}`), "Published and frozen").then(refresh)}>Publish (freeze)</button>}
          {!draft && <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/benchmarks/${v.suite_id}/versions?workspace_id=${ws}`, { copy_from: id }), "New draft version created").then((r) => { onChange(); if (r) onSelect(r.id); })}>New version from this</button>}
          {v.status === "published" && <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/benchmarks/versions/${id}/retire?workspace_id=${ws}`), "Retired").then(refresh)}>Retire</button>}
        </>
      }>
        <div className="row small" style={{ marginBottom: 8 }}>
          {Object.entries(counts).map(([k, n]: any) => <Badge key={k} v={`${k}: ${n}`} tone={k === "test" ? "info" : k === "unassigned" ? "warn" : ""} />)}
          <span className="muted">seed {v.split_seed}</span>
        </div>
        {v.summary?.questions && (
          <div className="small muted" style={{ marginBottom: 8 }}>
            {v.summary.total_marks} marks · subjects {Object.entries(v.summary.subjects).map(([k, n]) => `${k} (${n})`).join(", ")} · types {Object.entries(v.summary.question_types).map(([k, n]) => `${k} ${n}`).join(", ")} · {v.summary.official_answer_keys} official keys · {v.summary.not_auto_scorable} need human marking
          </div>
        )}
        {draft && (
          <div className="row inline" style={{ marginBottom: 8 }}>
            <span className="small">Split:</span>
            {(["dev", "validation", "test"] as const).map((k) => <label key={k} className="small">{k} <input type="number" step="0.05" value={split[k]} onChange={(e) => setSplit({ ...split, [k]: Number(e.target.value) })} style={{ width: 64 }} /></label>)}
            <label className="small">seed <input type="number" value={split.seed} onChange={(e) => setSplit({ ...split, seed: Number(e.target.value) })} style={{ width: 80 }} /></label>
            <button className="btn small" disabled={busy || !v.items.length} onClick={() => run(() => api.post(`/api/benchmarks/versions/${id}/splits?workspace_id=${ws}`, split), "Splits assigned (subject-stratified, reproducible)").then(reload)}>Assign splits</button>
          </div>
        )}
        <label className="check small"><input type="checkbox" checked={reveal} onChange={(e) => setReveal(e.target.checked)} /> Reveal hidden test questions and answer keys (logged in the audit trail; avoid while tuning prompts)</label>
      </Panel>
      <Panel tight title={`Questions (${v.items.length})`}>
        {!v.items.length ? <Empty title="No questions">Add approved questions from Dataset Studio.</Empty> : (
          <div className="scroll">
            <table className="t">
              <thead><tr><th>Split</th><th>Question</th><th>Subject</th><th>Type</th><th className="num">Marks</th>{draft && <th />}</tr></thead>
              <tbody>
                {v.items.map((i: any) => (
                  <tr key={i.item_id}>
                    <td><Badge v={i.split || "—"} tone={i.split === "test" ? "info" : ""} /></td>
                    <td className={i.hidden ? "muted" : ""}>{i.question_text?.slice(0, 160)}</td>
                    <td>{i.subject}</td><td className="small">{i.question_type}</td><td className="num">{i.marks}</td>
                    {draft && <td><button className="btn small" onClick={() => run(() => api.post(`/api/benchmarks/versions/${id}/questions/remove?workspace_id=${ws}`, { question_ids: [i.question_id] })).then(refresh)}>Remove</button></td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
      {adding && <AddQuestions version={v} onClose={() => (setAdding(false), refresh())} />}
    </>
  );
}

function AddQuestions({ version, onClose }: { version: any; onClose: () => void }) {
  const ws = useActiveWorkspaceId();
  const [filter, setFilter] = useState({ subject: "", q: "", status: version.purpose === "formal" ? "APPROVED" : "APPROVED,PENDING_REVIEW,GENERATED" });
  const { data } = useLoad(() => api.get(`/api/questions${qs({ ...filter, limit: 2000 })}`), [filter]);
  const { data: subjects } = useLoad(() => api.get("/api/documents/subjects/list"));
  const existing = new Set(version.items.map((i: any) => i.question_id));
  const [sel, setSel] = useState<Set<string>>(new Set());
  const { busy, run } = useAction();
  const items = (data?.items || []).filter((x: any) => !existing.has(x.id));
  return (
    <Modal title={`Add questions to ${version.suite.name} v${version.version}`} onClose={onClose} footer={
      <button className="btn primary" disabled={!sel.size || busy} onClick={() => run(async () => {
        const r = await api.post(`/api/benchmarks/versions/${version.id}/questions?workspace_id=${ws}`, { question_ids: [...sel] });
        if (r.rejected.length) throw new Error(`Added ${r.added}; rejected ${r.rejected.length}: ${r.rejected[0].reason}`);
        return r;
      }, "Added").then(onClose)}>Add {sel.size} question(s)</button>
    }>
      {version.purpose === "formal" && <div className="note small">Formal benchmarks accept APPROVED questions only.</div>}
      <div className="row inline" style={{ marginBottom: 8 }}>
        <input placeholder="Search" value={filter.q} onChange={(e) => setFilter({ ...filter, q: e.target.value })} />
        <select value={filter.subject} onChange={(e) => setFilter({ ...filter, subject: e.target.value })}><option value="">All subjects</option>{subjects?.map((s: string) => <option key={s}>{s}</option>)}</select>
        <button className="btn small" onClick={() => setSel(new Set(items.map((x: any) => x.id)))}>Select all {items.length}</button>
        <button className="btn small" onClick={() => setSel(new Set())}>Clear</button>
      </div>
      <div className="scroll" style={{ maxHeight: 440 }}>
        <table className="t">
          <tbody>
            {items.map((x: any) => (
              <tr key={x.id} className="click" onClick={() => setSel((s) => { const n = new Set(s); n.has(x.id) ? n.delete(x.id) : n.add(x.id); return n; })}>
                <td><input type="checkbox" readOnly checked={sel.has(x.id)} /></td>
                <td>{x.question_text.slice(0, 150)}</td><td>{x.subject}</td><td className="small">{x.question_type}</td><td className="num">{x.marks}</td><td><Badge v={x.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        {!items.length && <Empty title="No eligible questions" />}
      </div>
    </Modal>
  );
}
