import { useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, qs } from "../api";
import { Badge, Empty, Field, Loading, Modal, PageHead, Panel, fmt, useAction, useLoad, useToast } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

const TASKS = ["qa", "text_generation", "classification", "structured_output", "translation", "summarisation", "code_generation", "custom"];
const METHODS = ["auto", "exact_match", "normalized_match", "contains", "reference_tokens", "numeric", "json_schema", "classification", "judge", "human", "none"];
const SPLITS = ["train", "validation", "test"];
const METHOD_HINTS: Record<string, string> = {
  auto: "Task default: QA uses normalized_match; open-ended tasks use a judge only if configured.",
  exact_match: "Character-for-character comparison after trimming outer whitespace. Punctuation and wording must match.",
  normalized_match: "Case, punctuation and whitespace are ignored, but wording must still match. Paraphrases score incorrect.",
  contains: "The reference text must appear inside the response. This is lexical and can accept a sentence that contradicts the reference elsewhere.",
  reference_tokens: "Lexical token F1. It measures word overlap, not meaning, and is reported as partially correct at the threshold.",
  judge: "A configured model judge estimates correctness from the rubric. It is not ground truth and can be biased or self-consistent.",
  numeric: "Extracts the final number and applies the configured absolute/relative tolerance and optional unit.",
  json_schema: "Parses JSON and checks the configured schema subset: required, type, properties, items, enum and bounds.",
  classification: "Compares the predicted label with the expected label after normalisation; it does not judge explanations.",
  human: "No automatic score. The response waits for a human mark and review decision.",
  none: "No automatic score. Use this only when the task cannot be evaluated automatically.",
};

type Mapping = { source: string; target: string; role: string; required?: boolean };

function readFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",", 2)[1] || "");
    r.onerror = () => reject(r.error);
    r.readAsDataURL(file);
  });
}

function encodeText(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let bin = "";
  bytes.forEach((b) => (bin += String.fromCharCode(b)));
  return btoa(bin);
}

export default function Datasets() {
  const ws = useActiveWorkspaceId();
  const { data, error, reload } = useLoad(() => api.get(`/api/datasets${qs({ workspace_id: ws })}`), [ws]);
  const { busy, run } = useAction();
  const toast = useToast();
  const { id: routeId = "" } = useParams();
  const nav = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const sel = routeId;
  const ver = searchParams.get("version") || "";
  const setVer = (versionId: string) => {
    const next = new URLSearchParams(searchParams);
    if (versionId) next.set("version", versionId);
    else next.delete("version");
    setSearchParams(next, { replace: true });
  };
  const openDataset = (datasetId: string, versionId?: string) =>
    nav(`/datasets/${datasetId}${versionId ? `?version=${encodeURIComponent(versionId)}` : ""}`);
  const [search, setSearch] = useState("");
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState("");
  const [newTask, setNewTask] = useState("qa");
  const [wiz, setWiz] = useState<any>(null);
  const [fields, setFields] = useState<Mapping[]>([]);
  const [importOpts, setImportOpts] = useState({ dataset_id: "", name: "", task_type: "qa", evaluation: "auto", max_score: 1, labels: "", schema: "", tolerance: "", rubric: "", require_reference: false, deduplicate: true, split: "" });
  const [editing, setEditing] = useState<any>(null);
  const [pasteOpen, setPasteOpen] = useState(false);
  const [pasteText, setPasteText] = useState("");
  const [recSearch, setRecSearch] = useState("");
  const [recSplit, setRecSplit] = useState("");

  const detail = useLoad(
    () => (sel ? api.get(`/api/datasets/${sel}${qs({ workspace_id: ws })}`) : Promise.resolve(null)),
    [sel, ws],
  );
  const imports = useLoad(
    () => (sel ? api.get(`/api/datasets/${sel}/imports${qs({ workspace_id: ws })}`) : Promise.resolve([])),
    [sel, ws],
  );
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (data || []).filter((d: any) => !q || d.name.toLowerCase().includes(q) || (d.description || "").toLowerCase().includes(q));
  }, [data, search]);

  const versions = detail.data?.versions || [];
  const current = versions.find((v: any) => v.id === ver) || versions[versions.length - 1];
  const recordVersion = ver || current?.id || "";
  const records = useLoad(
    () => (recordVersion ? api.get(`/api/dataset-versions/${recordVersion}/records${qs({ workspace_id: ws, limit: 100, search: recSearch, split: recSplit })}`) : Promise.resolve(null)),
    [recordVersion, ws, recSearch, recSplit],
  );

  const createDataset = () =>
    run(() => api.post("/api/datasets", { workspace_id: ws, name: newName.trim(), task_type: newTask }), "Dataset created").then((r) => {
      if (r) {
        setCreating(false);
        setNewName("");
        openDataset(r.id);
        reload();
      }
    });

  const startImport = async (file: File | undefined) => {
    if (!file) return;
    try {
      const b64 = await readFile(file);
      const p = await api.post("/api/datasets/import/preview", { filename: file.name, content_base64: b64, task_type: importOpts.task_type });
      const suggested = (p.suggested_fields || []).map((f: any) => ({ source: f.source, target: f.target, role: f.role, required: !!f.required }));
      for (const c of p.columns || []) if (!suggested.some((f: Mapping) => f.source === c)) suggested.push({ source: c, target: c, role: "unused" });
      setFields(suggested);
      setWiz({ ...p, filename: file.name, content_base64: b64, step: 2 });
    } catch (e: any) {
      toast(String(e.message || e), true);
    }
  };

  const previewPasted = async () => {
    try {
      const b64 = encodeText(pasteText);
      const p = await api.post("/api/datasets/import/preview", { filename: "manual.json", content_base64: b64, task_type: importOpts.task_type });
      const suggested = (p.suggested_fields || []).map((f: any) => ({ source: f.source, target: f.target, role: f.role, required: !!f.required }));
      for (const c of p.columns || []) if (!suggested.some((f: Mapping) => f.source === c)) suggested.push({ source: c, target: c, role: "unused" });
      setFields(suggested);
      setWiz({ ...p, filename: "manual.json", content_base64: b64, step: 2 });
      setPasteOpen(false);
    } catch (e: any) {
      toast(String(e.message || e), true);
    }
  };

  const archiveDataset = () => {
    if (!sel || !confirm("Archive this dataset? It will be hidden from the list but its records and experiment links are kept.")) return;
    run(() => api.post(`/api/datasets/${sel}/archive${qs({ workspace_id: ws })}`), "Dataset archived").then(() => {
      nav("/datasets");
      reload();
    });
  };

  const deleteDataset = () => {
    if (!sel || !confirm("Delete this dataset? Datasets used by an experiment are refused; frozen versions cannot be deleted.")) return;
    run(() => api.del(`/api/datasets/${sel}${qs({ workspace_id: ws })}`), "Dataset deleted").then(() => {
      nav("/datasets");
      reload();
    });
  };

  const doImport = () => {
    if (!wiz) return;
    let evaluation: any = { method: importOpts.evaluation, max_score: Number(importOpts.max_score) || 1 };
    if (importOpts.evaluation === "classification") evaluation.labels = importOpts.labels.split(",").map((x) => x.trim()).filter(Boolean);
    if (importOpts.evaluation === "numeric") {
      evaluation.tolerance = importOpts.tolerance === "" ? undefined : Number(importOpts.tolerance);
    }
    if (importOpts.evaluation === "json_schema" && importOpts.schema.trim()) {
      try {
        evaluation.schema = JSON.parse(importOpts.schema);
      } catch {
        toast("JSON schema is not valid JSON", true);
        return;
      }
    }
    if (importOpts.evaluation === "judge" && importOpts.rubric.trim()) {
      try {
        evaluation.rubric = JSON.parse(importOpts.rubric);
      } catch {
        toast("Rubric must be a JSON array of criteria", true);
        return;
      }
    }
    const mapped = fields.filter((f) => f.role !== "unused").map((f) => ({ ...f, required: !!f.required }));
    run(
      () => api.post("/api/datasets/import", {
        workspace_id: ws, dataset_id: importOpts.dataset_id || null, dataset_name: importOpts.name || wiz.filename.replace(/\.[^.]+$/, ""),
        task_type: importOpts.dataset_id ? (data?.find((d: any) => d.id === importOpts.dataset_id)?.task_type || importOpts.task_type) : importOpts.task_type,
        filename: wiz.filename, content_base64: wiz.content_base64, fields: mapped,
        evaluation, require_reference: importOpts.require_reference, deduplicate: importOpts.deduplicate,
        split: importOpts.split || null,
      }),
      "Import finished",
    ).then((r) => {
      if (r) {
        setWiz({ ...wiz, result: r });
        openDataset(r.dataset_id, r.version_id);
        reload();
        detail.reload();
        imports.reload();
      }
    });
  };

  const split = (strategy: string) => {
    if (!current) return;
    const seed = strategy === "random" ? 1234 : 1234;
    run(() => api.post(`/api/dataset-versions/${current.id}/splits${qs({ workspace_id: ws })}`, { strategy, seed, ratios: { train: 0.7, validation: 0.15, test: 0.15 }, stratify_by: "category" }), "Splits assigned")
      .then(() => (detail.reload(), setVer(current.id)));
  };

  const freeze = () => {
    if (!current) return;
    run(() => api.post(`/api/dataset-versions/${current.id}/freeze${qs({ workspace_id: ws })}`), "Version frozen — it can now be evaluated").then(() => (detail.reload(), reload()));
  };

  const saveRecord = () => {
    if (!editing) return;
    run(() => api.patch(`/api/dataset-records/${editing.id}${qs({ workspace_id: ws })}`, {
      input: JSON.parse(editing.input_text), reference: JSON.parse(editing.reference_text), metadata: JSON.parse(editing.metadata_text), split: editing.split || null,
    }), "Record updated").then((r) => r && (setEditing(null), records.reload()));
  };

  return (
    <>
      <PageHead
        title="Datasets"
        desc="Import CSV, JSON, JSONL or XLSX data, map fields explicitly, inspect rejected rows, assign reproducible splits, freeze an immutable version and export it. Field mapping is never guessed silently."
        children={
          <>
            <input placeholder="Search datasets" value={search} onChange={(e) => setSearch(e.target.value)} style={{ width: 220 }} />
            <button className="btn" onClick={() => setCreating(true)}>New empty dataset</button>
            <button className="btn" onClick={() => setPasteOpen(true)}>Paste JSON</button>
            <label className="btn primary" style={{ cursor: "pointer" }}>
              Import file
              <input type="file" accept=".csv,.json,.jsonl,.ndjson,.xlsx" style={{ display: "none" }} onChange={(e) => startImport(e.target.files?.[0])} />
            </label>
          </>
        }
      />

      <div className="stats">
        <div className="stat"><div className="k">Datasets</div><div className="v">{data?.length ?? "—"}</div><div className="s">in this workspace</div></div>
        <div className="stat"><div className="k">Records</div><div className="v">{data ? data.reduce((a: number, d: any) => a + (d.latest_version?.record_count || 0), 0) : "—"}</div><div className="s">latest versions</div></div>
        <div className="stat"><div className="k">Frozen versions</div><div className="v">{data ? data.filter((d: any) => d.latest_version?.status === "frozen").length : "—"}</div><div className="s">ready for evaluation</div></div>
      </div>

      <div className="split">
        <Panel tight title={`Datasets (${filtered.length})`}>
          {!data ? <Loading error={error} /> : !filtered.length ? <Empty title="No datasets in this workspace">Import a file to create one.</Empty> : (
            <table className="t">
              <thead><tr><th>Name</th><th>Task</th><th>Latest version</th><th className="num">Records</th><th>Splits</th><th>Updated</th><th /></tr></thead>
              <tbody>
                {filtered.map((d: any) => (
                  <tr key={d.id} className={sel === d.id ? "sel" : ""}>
                    <td><b>{d.name}</b><div className="mono muted">{d.id}</div>{d.description && <div className="small muted">{d.description}</div>}</td>
                    <td><Badge v={d.task_type} tone="info" /></td>
                    <td>{d.latest_version ? <>v{d.latest_version.version} <Badge v={d.latest_version.status} /></> : <span className="muted">none</span>}</td>
                    <td className="num">{d.latest_version?.record_count ?? 0}</td>
                    <td className="small mono">{d.latest_version?.stats?.splits ? JSON.stringify(d.latest_version.stats.splits) : "—"}</td>
                    <td className="small">{fmt.date(d.updated_at)}</td>
                    <td><button className="btn small" onClick={() => openDataset(d.id, d.latest_version?.id)}>Open</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>

        <Panel title={detail.data ? `${detail.data.name}` : "Dataset detail"} actions={sel && (
          <div className="row">
            <button className="btn small" onClick={() => run(() => api.post(`/api/datasets/${sel}/duplicate${qs({ workspace_id: ws })}`, { workspace_id: ws }), "Dataset duplicated").then(reload)}>Duplicate</button>
            <button className="btn small" disabled={busy} onClick={archiveDataset}>Archive</button>
            <button className="btn small danger" disabled={busy} onClick={deleteDataset}>Delete</button>
          </div>
        )}>
          {!sel ? <Empty title="Select a dataset" /> : !detail.data ? <Loading error={detail.error} /> : (
            <>
              <div className="note">{detail.data.task_type} · {detail.data.versions.length} version(s) · updated {fmt.date(detail.data.updated_at)}</div>
              <h3>Versions</h3>
              <table className="t">
                <thead><tr><th>Version</th><th>Status</th><th className="num">Records</th><th>Created</th><th /></tr></thead>
                <tbody>
                  {detail.data.versions.map((v: any) => (
                    <tr key={v.id} className={current?.id === v.id ? "sel" : ""}>
                      <td>v{v.version}</td><td><Badge v={v.status} /></td><td className="num">{v.record_count}</td>
                      <td className="small">{fmt.date(v.created_at)}</td>
                      <td><button className="btn small" onClick={() => setVer(v.id)}>Inspect</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {current && (
                <>
                  <h3>Version v{current.version} actions</h3>
                  <div className="row">
                    <button className="btn small" disabled={busy || current.status === "frozen"} onClick={() => split("random")}>Random split (seed 1234)</button>
                    <button className="btn small" disabled={busy || current.status === "frozen"} onClick={() => split("stratified")}>Stratified by category</button>
                    <button className="btn small primary" disabled={busy || current.status === "frozen" || !current.record_count} onClick={freeze}>Freeze version</button>
                    {["csv", "json", "jsonl", "xlsx"].map((f) => (
                      <a key={f} className="btn small" href={`/api/dataset-versions/${current.id}/export.${f}${qs({ workspace_id: ws })}`}>Export {f.toUpperCase()}</a>
                    ))}
                  </div>
                  <div className="note warn" style={{ marginTop: 10 }}>Frozen versions are immutable outputs of this import. Create a new version (re-import) to change data; experiments always reference a frozen version.</div>
                  <h3>Evaluation and schema</h3>
                  <pre className="text">{JSON.stringify({ evaluation: current.schema?.evaluation, fields: current.schema?.fields, instruction: current.schema?.instruction }, null, 2)}</pre>
                  <div className="row" style={{ margin: "14px 0 6px" }}>
                    <h3 style={{ margin: 0 }}>Records ({records.data?.total ?? current.record_count})</h3>
                    <span className="spacer" />
                    <input placeholder="Search records" value={recSearch} onChange={(e) => setRecSearch(e.target.value)} style={{ width: 180 }} />
                    <select value={recSplit} onChange={(e) => setRecSplit(e.target.value)} style={{ width: 140 }}>
                      <option value="">All splits</option>
                      {SPLITS.map((s) => <option key={s}>{s}</option>)}
                    </select>
                  </div>
                  {!records.data ? <Loading error={records.error} /> : !records.data.records.length ? <Empty title="No records" /> : (
                    <div className="scroll" style={{ maxHeight: 360 }}>
                      <table className="t">
                        <thead><tr><th>ID</th><th>Input</th><th>Reference</th><th>Split</th><th>Metadata</th><th /></tr></thead>
                        <tbody>
                          {records.data.records.map((r: any) => (
                            <tr key={r.id}>
                              <td className="mono small">{r.external_id || r.id}</td>
                              <td className="small" style={{ maxWidth: 240 }}>{JSON.stringify(r.input).slice(0, 160)}</td>
                              <td className="small" style={{ maxWidth: 200 }}>{JSON.stringify(r.reference).slice(0, 140)}</td>
                              <td>{r.split ? <Badge v={r.split} /> : <span className="muted">unassigned</span>}</td>
                              <td className="small mono">{JSON.stringify(r.metadata).slice(0, 100)}</td>
                              <td>{current.status !== "frozen" && <button className="btn small" onClick={() => setEditing({ ...r, input_text: JSON.stringify(r.input, null, 2), reference_text: JSON.stringify(r.reference, null, 2), metadata_text: JSON.stringify(r.metadata, null, 2) })}>Edit</button>}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              )}
              <h3>Import history</h3>
              {!imports.data ? <Loading /> : !imports.data.length ? <div className="muted small">No imports recorded.</div> : (
                <table className="t">
                  <thead><tr><th>File</th><th>Status</th><th className="num">Imported</th><th className="num">Rejected</th><th>When</th><th /></tr></thead>
                  <tbody>
                    {imports.data.map((i: any) => (
                      <tr key={i.id}>
                        <td className="small">{i.filename}</td><td><Badge v={i.status} /></td>
                        <td className="num">{i.imported_rows}</td><td className="num">{i.rejected_rows}</td>
                        <td className="small">{fmt.date(i.created_at)}</td>
                        <td>{i.rejected_rows > 0 && <a className="small" href={`/api/dataset-imports/${i.id}/errors.csv${qs({ workspace_id: ws })}`}>Error report</a>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </>
          )}
        </Panel>
      </div>

      {pasteOpen && (
        <Modal title="Paste records as JSON" onClose={() => setPasteOpen(false)}
          footer={<><button className="btn" onClick={() => setPasteOpen(false)}>Cancel</button><button className="btn primary" disabled={!pasteText.trim()} onClick={previewPasted}>Preview and map fields</button></>}>
          <Field label="JSON array of objects" hint="Every object becomes one record. You will map its fields to input, reference and metadata on the next screen.">
            <textarea value={pasteText} onChange={(e) => setPasteText(e.target.value)} style={{ minHeight: 220 }} placeholder={'[{"question": "What is 2+2?", "answer": "4", "category": "arithmetic"}]'} />
          </Field>
        </Modal>
      )}

      {creating && (
        <Modal title="New empty dataset" onClose={() => setCreating(false)} footer={<><button className="btn" onClick={() => setCreating(false)}>Cancel</button><button className="btn primary" disabled={busy || !newName.trim()} onClick={createDataset}>Create</button></>}>
          <Field label="Name"><input value={newName} onChange={(e) => setNewName(e.target.value)} /></Field>
          <Field label="Task type"><select value={newTask} onChange={(e) => setNewTask(e.target.value)}>{TASKS.map((t) => <option key={t}>{t}</option>)}</select></Field>
          <div className="note">You can import a file into this dataset immediately afterwards. The task type cannot change once a version exists.</div>
        </Modal>
      )}

      {wiz && (
        <Modal
          title={`Import ${wiz.filename} — map fields`}
          onClose={() => setWiz(null)}
          footer={<>
            <button className="btn" onClick={() => setWiz(null)}>Close</button>
            {wiz.step === 2 && <button className="btn primary" disabled={busy} onClick={doImport}>Validate and import</button>}
          </>}
        >
          <div className="row" style={{ marginBottom: 10 }}>
            <Badge v={wiz.format} tone="info" /> <span className="small">{wiz.row_count} data rows</span>
            <Badge v={`max ${wiz.limits?.max_rows} rows`} />
          </div>
          <div className="split">
            <div>
              <Field label="Import into">
                <select value={importOpts.dataset_id} onChange={(e) => setImportOpts({ ...importOpts, dataset_id: e.target.value })}>
                  <option value="">Create a new dataset</option>
                  {(data || []).map((d: any) => <option key={d.id} value={d.id}>{d.name} ({d.task_type})</option>)}
                </select>
              </Field>
              {!importOpts.dataset_id ? (
                <>
                  <Field label="New dataset name"><input value={importOpts.name} onChange={(e) => setImportOpts({ ...importOpts, name: e.target.value })} placeholder={wiz.filename.replace(/\.[^.]+$/, "")} /></Field>
                  <Field label="Task type"><select value={importOpts.task_type} onChange={(e) => setImportOpts({ ...importOpts, task_type: e.target.value })}>{TASKS.map((t) => <option key={t}>{t}</option>)}</select></Field>
                </>
              ) : <div className="note">The existing dataset's task type and evaluation are reused for this new version.</div>}
              <Field label="Evaluation method" hint="auto uses the task type default. Missing references are reported as skipped, never scored as zero.">
                <select value={importOpts.evaluation} onChange={(e) => setImportOpts({ ...importOpts, evaluation: e.target.value })}>
                  {METHODS.map((m) => <option key={m}>{m}</option>)}
                </select>
              </Field>
              {METHOD_HINTS[importOpts.evaluation] && <div className="note small">{METHOD_HINTS[importOpts.evaluation]}</div>}
              <div className="grid2">
                <Field label="Maximum score"><input type="number" min={0.01} value={importOpts.max_score} onChange={(e) => setImportOpts({ ...importOpts, max_score: Number(e.target.value) })} /></Field>
                <Field label="Default split"><select value={importOpts.split} onChange={(e) => setImportOpts({ ...importOpts, split: e.target.value })}><option value="">Assign later</option>{SPLITS.map((s) => <option key={s}>{s}</option>)}</select></Field>
              </div>
              {importOpts.evaluation === "classification" && <Field label="Labels (comma separated)"><input value={importOpts.labels} onChange={(e) => setImportOpts({ ...importOpts, labels: e.target.value })} /></Field>}
              {importOpts.evaluation === "numeric" && <Field label="Absolute tolerance"><input value={importOpts.tolerance} onChange={(e) => setImportOpts({ ...importOpts, tolerance: e.target.value })} placeholder="e.g. 0.01" /></Field>}
              {importOpts.evaluation === "json_schema" && <Field label="JSON schema" hint="Required, type, properties, items, enum, minimum and maximum are enforced."><textarea value={importOpts.schema} onChange={(e) => setImportOpts({ ...importOpts, schema: e.target.value })} placeholder='{"type":"object","required":["name"]}' /></Field>}
              {importOpts.evaluation === "judge" && <Field label="Rubric criteria (JSON)" hint='Optional list, e.g. [{"id":"c1","description":"Correct result","marks":1}]'><textarea value={importOpts.rubric} onChange={(e) => setImportOpts({ ...importOpts, rubric: e.target.value })} /></Field>}
              <div className="check"><input type="checkbox" checked={importOpts.require_reference} onChange={(e) => setImportOpts({ ...importOpts, require_reference: e.target.checked })} /><span>Reject rows without a reference (otherwise they are imported and reported as skipped at evaluation).</span></div>
              <div className="check"><input type="checkbox" checked={importOpts.deduplicate} onChange={(e) => setImportOpts({ ...importOpts, deduplicate: e.target.checked })} /><span>Reject duplicate rows within this file.</span></div>
            </div>
            <div>
              <h3>Field mapping</h3>
              <div className="scroll" style={{ maxHeight: 400 }}>
                <table className="t">
                  <thead><tr><th>Column</th><th>Role</th><th>Target</th><th>Req.</th></tr></thead>
                  <tbody>
                    {fields.map((f, i) => (
                      <tr key={f.source}>
                        <td className="mono small">{f.source}</td>
                        <td>
                          <select value={f.role} onChange={(e) => setFields(fields.map((x, j) => (j === i ? { ...x, role: e.target.value } : x)))}>
                            {["input", "reference", "metadata", "id", "split", "unused"].map((r) => <option key={r}>{r}</option>)}
                          </select>
                        </td>
                        <td><input value={f.target} disabled={["unused", "id", "split"].includes(f.role)} onChange={(e) => setFields(fields.map((x, j) => (j === i ? { ...x, target: e.target.value } : x)))} /></td>
                        <td><input type="checkbox" checked={!!f.required} disabled={!["input", "reference"].includes(f.role)} onChange={(e) => setFields(fields.map((x, j) => (j === i ? { ...x, required: e.target.checked } : x)))} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <h3>Preview</h3>
              <div className="scroll" style={{ maxHeight: 220 }}>
                <table className="t">
                  <thead><tr>{(wiz.columns || []).map((c: string) => <th key={c}>{c}</th>)}</tr></thead>
                  <tbody>
                    {(wiz.sample || []).map((row: any, i: number) => <tr key={i}>{(wiz.columns || []).map((c: string) => <td key={c} className="small">{String(row[c] ?? "")}</td>)}</tr>)}
                  </tbody>
                </table>
              </div>
              {wiz.result && (
                <div className="note" style={{ marginTop: 10 }}>
                  Imported {wiz.result.imported}, rejected {wiz.result.rejected}, duplicates {wiz.result.duplicates}.
                  {wiz.result.errors?.length > 0 && (
                    <div style={{ marginTop: 8 }}>
                      <b>First rejected rows</b>
                      <ul className="small">{wiz.result.errors.slice(0, 8).map((e: any, i: number) => <li key={i}>Row {e.row}: {e.errors.join("; ")}</li>)}</ul>
                      <a href={`/api/dataset-imports/${wiz.result.import_id}/errors.csv${qs({ workspace_id: ws })}`}>Download full error report</a>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </Modal>
      )}

      {editing && (
        <Modal title={`Edit record ${editing.external_id || editing.id}`} onClose={() => setEditing(null)} footer={<><button className="btn" onClick={() => setEditing(null)}>Cancel</button><button className="btn primary" disabled={busy} onClick={saveRecord}>Save</button></>}>
          <Field label="Input (JSON)"><textarea value={editing.input_text} onChange={(e) => setEditing({ ...editing, input_text: e.target.value })} style={{ minHeight: 110 }} /></Field>
          <Field label="Reference (JSON)"><textarea value={editing.reference_text} onChange={(e) => setEditing({ ...editing, reference_text: e.target.value })} style={{ minHeight: 80 }} /></Field>
          <Field label="Metadata (JSON)"><textarea value={editing.metadata_text} onChange={(e) => setEditing({ ...editing, metadata_text: e.target.value })} style={{ minHeight: 80 }} /></Field>
          <Field label="Split"><select value={editing.split || ""} onChange={(e) => setEditing({ ...editing, split: e.target.value })}><option value="">unassigned</option>{SPLITS.map((s) => <option key={s}>{s}</option>)}</select></Field>
        </Modal>
      )}
    </>
  );
}
