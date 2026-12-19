import { Fragment, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, qs } from "../api";
import { Badge, Empty, Field, Loading, PageHead, Panel, Tabs, useAction, useLoad, useToast } from "../components/ui";
import { setActiveWorkspace, useActiveWorkspaceId } from "../workspace";

const SUBJECTS = ["mathematics", "english", "geography", "history", "chemistry"];
const SUBJECT_LABEL: Record<string, string> = {
  mathematics: "Mathematics", english: "English", geography: "Geography", history: "History", chemistry: "Chemistry",
};
const APPROVED = "approved_for_benchmarking";

function pct(n: number, d: number) {
  return d ? `${Math.round((100 * n) / d)}%` : "0%";
}

function statusOf(r: any) {
  return r?.metadata?.verification_status || "not_declared";
}

function RecordDetail({ r }: { r: any }) {
  const m = r.metadata || {};
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div><b>Question.</b> {r.input?.question}</div>
      <div><b>Reference answer.</b> {r.reference?.answer}</div>
      <div><b>Explanation.</b> {m.reference_explanation || "—"}</div>
      <div>
        <b>Rubric.</b>{" "}
        {(m.rubric || []).map((x: any, i: number) => `${x.criterion} (${x.marks})`).join("; ") || "—"}
        {" · "}Max marks: {m.max_marks ?? "—"}
      </div>
      <div className="row" style={{ gap: 8 }}>
        <Badge v={statusOf(r)} />
        <Badge v={m.difficulty || "unrated"} />
        <Badge v={m.question_type || "question"} />
        <span className="muted">Evaluator: {m.evaluation?.method || "none"} · Topic: {m.topic || "—"} · Split: {r.split || "unassigned"}</span>
      </div>
      <div className="muted">Provenance: {m.provenance || "—"}</div>
      {m.review_note && <div className="muted">Review note: {m.review_note}</div>}
    </div>
  );
}

export default function SubjectBenchmarks() {
  const ws = useActiveWorkspaceId();
  const nav = useNavigate();
  const toast = useToast();
  const { run, busy } = useAction();
  const summary = useLoad(() => api.get(`/api/subject-benchmarks${qs({ workspace_id: ws })}`), [ws]);
  const [subject, setSubject] = useState("mathematics");
  const [versionId, setVersionId] = useState("");
  const [filter, setFilter] = useState("pending");
  const [selected, setSelected] = useState<string[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [modelIds, setModelIds] = useState<string[]>([]);
  const [repeats, setRepeats] = useState(1);
  const [name, setName] = useState("");
  const [note, setNote] = useState("Reviewed against the reference answer and rubric in a local operator session.");
  const [switching, setSwitching] = useState(false);

  const card = (summary.data?.subjects || []).find((s: any) => s.subject === subject);
  const versions = card?.versions || [];
  const version = versions.find((v: any) => v.version_id === versionId) || versions[0] || null;
  const records = useLoad(
    () => version ? api.get(`/api/dataset-versions/${version.version_id}/records${qs({ workspace_id: ws, limit: 1000 })}`) : Promise.resolve({ records: [], total: 0 }),
    [version?.version_id, ws],
  );

  useEffect(() => {
    setVersionId("");
    setSelected([]);
    setOpen(null);
    setName("");
  }, [subject, ws]);
  useEffect(() => {
    if (!versionId && versions[0]) setVersionId(versions[0].version_id);
  }, [versions, versionId]);
  useEffect(() => {
    if (!name && subject) setName(`${SUBJECT_LABEL[subject]} benchmark ${new Date().toISOString().slice(0, 10)}`);
  }, [subject, name]);

  const rows = records.data?.records || [];
  const pending = rows.filter((r: any) => statusOf(r) !== APPROVED && statusOf(r) !== "rejected");
  const approved = rows.filter((r: any) => statusOf(r) === APPROVED);
  const shown = useMemo(() => {
    if (filter === "pending") return pending;
    if (filter === "approved") return approved;
    if (filter === "rejected") return rows.filter((r: any) => statusOf(r) === "rejected");
    return rows;
  }, [filter, rows, pending, approved]);

  function toggle(id: string) {
    setSelected((s) => s.includes(id) ? s.filter((x) => x !== id) : [...s, id]);
  }
  function toggleAll() {
    const ids = shown.map((r: any) => r.id);
    setSelected((s) => ids.every((id: string) => s.includes(id)) ? s.filter((x) => !ids.includes(x)) : Array.from(new Set([...s, ...ids])));
  }
  async function review(status: string) {
    if (!version || !selected.length) return toast("Select at least one question first", true);
    if (status === APPROVED && !window.confirm(
      `Mark ${selected.length} question(s) approved for benchmarking?\n\nThis records that you reviewed the question, reference answer and rubric. It does not make the dataset externally validated.`,
    )) return;
    const r: any = await run(() => api.post(`/api/dataset-versions/${version.version_id}/review${qs({ workspace_id: ws })}`, {
      record_ids: selected, status, note,
    }), `Updated ${selected.length} question(s)`);
    if (r) {
      setSelected([]);
      records.reload();
      summary.reload();
    }
  }
  async function freeze() {
    if (!version) return;
    if (!window.confirm("Freeze this version? Frozen versions are immutable and become available to experiments.")) return;
    const r: any = await run(() => api.post(`/api/dataset-versions/${version.version_id}/freeze${qs({ workspace_id: ws })}`), "Version frozen");
    if (r) { records.reload(); summary.reload(); }
  }
  async function start() {
    if (!version) return;
    if (!modelIds.length) return toast("Select at least one model", true);
    if (version.status !== "frozen") return toast("Freeze the dataset version before starting an experiment", true);
    const r: any = await run(() => api.post("/api/experiments", {
      name, workspace_id: ws, dataset_version_id: version.version_id, model_ids: modelIds,
      split: "test", repeats, start: true, measure_hardware: true,
    }), "Benchmark queued");
    if (r?.id) nav(`/experiments/${r.id}`);
  }

  if (summary.error) return <Loading error={summary.error} />;
  if (!summary.data) return <Loading />;

  const models = summary.data.models || [];
  const frozen = version?.status === "frozen";
  const canFreeze = version?.freeze_ready && !frozen;

  return (
    <>
      <PageHead
        title="Subject benchmarks"
        desc="Five independent, versioned evaluation sets. A subject never borrows questions from another subject. Only questions approved for benchmarking can be frozen and run."
      >
        <Badge v={summary.data.workspace_name} />
      </PageHead>

      <div className="grid cols5" style={{ marginBottom: 14 }}>
        {SUBJECTS.map((s) => {
          const c = (summary.data.subjects || []).find((x: any) => x.subject === s);
          const v = c?.latest;
          const on = s === subject;
          return (
            <button key={s} className={`card ${on ? "on" : ""}`} onClick={() => setSubject(s)}
              style={{ textAlign: "left", borderColor: on ? "var(--accent)" : undefined }}>
              <div className="row between"><b>{SUBJECT_LABEL[s]}</b><Badge v={v?.status || "missing"} /></div>
              <div className="muted" style={{ marginTop: 6 }}>
                {v ? `${v.total} questions · ${v.approved} approved` : "Not installed"}
              </div>
              <div className="muted">{v ? `v${v.version} · hash ${v.dataset_sha256.slice(0, 12)}…` : "Run the seed script"}</div>
            </button>
          );
        })}
      </div>

      {!version ? (
        <Empty title={`No ${SUBJECT_LABEL[subject]} dataset in this workspace`}>
          <p>The five subject datasets are installed in the workspace <b>Nexora Five-Subject Benchmarks</b>.</p>
          <button className="btn primary" disabled={switching} onClick={async () => {
            setSwitching(true);
            try {
              const workspaces: any[] = await api.get("/api/workspaces");
              const target = workspaces.find((w: any) => w.name === "Nexora Five-Subject Benchmarks");
              if (target) { setActiveWorkspace(target.id); summary.reload(); }
              else toast("Benchmark workspace not found. Run scripts/seed_five_subject_datasets.py.", true);
            } catch (e: any) { toast(String(e.message || e), true); }
            finally { setSwitching(false); }
          }}>Switch to benchmark workspace</button>
        </Empty>
      ) : (
        <>
          <Panel title={`${SUBJECT_LABEL[subject]} · version ${version.version}`} actions={
            <div className="row">
              {versions.length > 1 && (
                <select value={version.version_id} onChange={(e) => { setVersionId(e.target.value); setSelected([]); }}>
                  {versions.map((v: any) => <option key={v.version_id} value={v.version_id}>v{v.version} ({v.status})</option>)}
                </select>
              )}
              <Badge v={version.status} />
            </div>
          }>
            <div className="grid cols4">
              <div><div className="muted">Questions</div><h2>{version.total}</h2></div>
              <div><div className="muted">Approved</div><h2>{version.approved} <small>{pct(version.approved, version.total)}</small></h2></div>
              <div><div className="muted">Pending review</div><h2>{version.pending}</h2></div>
              <div><div className="muted">Rejected</div><h2>{version.rejected}</h2></div>
            </div>
            <div className="grid cols2" style={{ marginTop: 12 }}>
              <div>
                <div className="muted">Difficulty</div>
                <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                  {Object.entries(version.difficulty || {}).map(([k, n]) => <Badge key={k} v={`${k}: ${n}`} tone="info" />)}
                </div>
              </div>
              <div>
                <div className="muted">Splits (train / dev / test)</div>
                <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                  {["train", "dev", "test"].map((k) => <Badge key={k} v={`${k}: ${(version.splits || {})[k] || 0}`} tone="info" />)}
                  <Badge v={`seed ${version.split_seed ?? "—"}`} tone="info" />
                </div>
              </div>
            </div>
            <div className="grid cols2" style={{ marginTop: 12 }}>
              <div>
                <div className="muted">Topic coverage</div>
                <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                  {Object.entries(version.topics || {}).map(([k, n]) => <Badge key={k} v={`${k}: ${n}`} />)}
                </div>
              </div>
              <div>
                <div className="muted">Dataset hash (canonical)</div>
                <code style={{ wordBreak: "break-all" }}>{version.dataset_sha256}</code>
                <div className="muted">Source artifact SHA-256 (questions.v1.0.0.json): {version.source_artifact_sha256 || version.source_sha256 || "—"}</div>
              </div>
            </div>
            <div className="row" style={{ marginTop: 12 }}>
              {canFreeze
                ? <button className="btn primary" disabled={busy} onClick={freeze}>Freeze approved version</button>
                : frozen
                  ? <Badge v="frozen · experiments enabled" tone="ok" />
                  : <span className="note warn">Freeze blocked: {Object.entries(version.freeze_blockers || {}).map(([k, n]) => `${k}=${n}`).join(", ") || "approve every question first"}</span>}
            </div>
          </Panel>

          <Panel title="Question review" actions={
            <div className="row">
              <Tabs tabs={[{ id: "pending", label: `Pending (${pending.length})` }, { id: "approved", label: `Approved (${approved.length})` }, { id: "all", label: "All" }]} value={filter} onChange={setFilter} />
            </div>
          }>
            <div className="note">
              Approval is a human judgement. Select questions only after checking the question, reference answer and rubric.
              Automated checks confirm structure, not educational accuracy. Rejected questions cannot remain in a frozen benchmark.
            </div>
            <div className="row wrap" style={{ gap: 8, margin: "10px 0" }}>
              <Field label="Review note"><input value={note} onChange={(e) => setNote(e.target.value)} style={{ minWidth: 320 }} /></Field>
              <button className="btn small" onClick={toggleAll}>Select shown</button>
              <button className="btn small primary" disabled={!selected.length || busy} onClick={() => review(APPROVED)}>Mark selected approved</button>
              <button className="btn small" disabled={!selected.length || busy} onClick={() => review("rejected")}>Reject selected</button>
              <span className="muted">{selected.length} selected</span>
            </div>
            {records.loading ? <Loading /> : shown.length === 0 ? <Empty title="Nothing in this filter" /> : (
              <div className="tablewrap">
                <table>
                  <thead><tr><th></th><th>ID</th><th>Question</th><th>Topic</th><th>Difficulty</th><th>Marks</th><th>Evaluator</th><th>Status</th></tr></thead>
                  <tbody>
                    {shown.map((r: any) => (
                      <Fragment key={r.id}>
                        <tr>
                          <td><input type="checkbox" checked={selected.includes(r.id)} onChange={() => toggle(r.id)} aria-label={`Select ${r.external_id}`} /></td>
                          <td><button className="link" onClick={() => setOpen(open === r.id ? null : r.id)}>{r.external_id}</button></td>
                          <td>{String(r.input?.question || "").slice(0, 110)}{String(r.input?.question || "").length > 110 ? "…" : ""}</td>
                          <td>{r.metadata?.topic}</td>
                          <td>{r.metadata?.difficulty}</td>
                          <td>{r.metadata?.max_marks}</td>
                          <td>{r.metadata?.evaluation?.method}</td>
                          <td><Badge v={statusOf(r)} /></td>
                        </tr>
                        {open === r.id && <tr><td colSpan={8}><RecordDetail r={r} /></td></tr>}
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <Panel title="Run benchmark">
            <div className="grid cols2">
              <div>
                <Field label="Experiment name"><input value={name} onChange={(e) => setName(e.target.value)} /></Field>
                <Field label="Split" hint="The protected test split is fixed for comparable model runs.">
                  <input value="test" disabled />
                </Field>
                <Field label="Repeats per question" hint="Use 1 for the first run. Repeats increase cost and time.">
                  <input type="number" min={1} max={5} value={repeats} onChange={(e) => setRepeats(Math.max(1, Math.min(5, Number(e.target.value) || 1)))} />
                </Field>
              </div>
              <div>
                <div className="muted" style={{ marginBottom: 6 }}>Models (same test questions and generation settings)</div>
                {models.length === 0 ? <Empty title="No models registered" /> : models.map((m: any) => (
                  <label key={m.id} className="row" style={{ gap: 8, marginBottom: 6 }}>
                    <input type="checkbox" checked={modelIds.includes(m.id)}
                      onChange={() => setModelIds((s) => s.includes(m.id) ? s.filter((x) => x !== m.id) : [...s, m.id])} />
                    <span>{m.name}</span>
                    <Badge v={m.ready ? "runtime loaded" : m.verification_status} tone={m.ready ? "ok" : "warn"} />
                    <span className="muted">{m.quantization || m.file_format || m.runtime}</span>
                  </label>
                ))}
              </div>
            </div>
            <div className="row" style={{ marginTop: 10 }}>
              <button className="btn primary" disabled={busy || !frozen || !modelIds.length || !version.approved} onClick={start}>
                Start test benchmark
              </button>
              {!frozen && <span className="note warn">The version must be frozen after all questions are approved.</span>}
              {frozen && modelIds.length === 0 && <span className="note warn">Select one or more models.</span>}
            </div>
          </Panel>

          <Panel title="Previous experiments">
            {version.experiments?.length ? (
              <div className="tablewrap">
                <table>
                  <thead><tr><th>Name</th><th>Status</th><th>Models</th><th>Split</th><th>Created</th></tr></thead>
                  <tbody>
                    {version.experiments.map((e: any) => (
                      <tr key={e.id}>
                        <td><button className="link" onClick={() => nav(`/experiments/${e.id}`)}>{e.name}</button></td>
                        <td><Badge v={e.status} /></td><td>{e.models}</td><td>{e.split}</td>
                        <td>{new Date(e.created_at).toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <Empty title="No experiments for this version yet" />}
          </Panel>

          <div className="note">
            Isolation: this page resolves exactly one dataset version for {SUBJECT_LABEL[subject]}. An experiment stores that
            version id and hash in its frozen configuration; changing this page cannot mix another subject into a run.
            Scores cover only questions with an applicable evaluator. Human-only items remain pending review and are not
            silently scored as zero.
          </div>
        </>
      )}
    </>
  );
}
