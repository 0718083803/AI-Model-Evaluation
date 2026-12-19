import { useEffect, useMemo, useState } from "react";
import { api, qs } from "../api";
import { Badge, Empty, Field, Loading, Modal, PageHead, Panel, fmt, useAction, useLoad, useToast } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

const SUBJECT_LABEL: Record<string, string> = {
  mathematics: "Mathematics", english: "English", geography: "Geography", history: "History", chemistry: "Chemistry",
};

function importedAt(model: any): string | null {
  return model?.imported?.imported_at || null;
}

function modelState(model: any): string {
  return model?.state || (model?.status === "imported" ? "completed" : "pending");
}

function stateTone(state: string): string {
  if (state === "completed") return "ok";
  if (state === "failed") return "bad";
  return "warn";
}

const RUNBOOK_STEPS: { title: string; body: string }[] = [
  {
    title: "Prepare a bundle",
    body: "Choose a frozen dataset version (one subject), select 1–4 models and click Prepare bundle. Download the bundle JSONL. Repeat for each subject you want to test so every subject has its own run.",
  },
  {
    title: "Open the Kaggle notebook",
    body: "Create a private Kaggle notebook, enable a GPU accelerator (Settings → Accelerator) and Internet, then import remote/kaggle/nexora_remote_benchmark.ipynb from the repository.",
  },
  {
    title: "Upload the bundle",
    body: "Upload each bundle JSONL as a private Kaggle dataset (or into the notebook working folder), named by subject such as mathematics_bundle.jsonl. For Gemma 3, accept its licence on Hugging Face and add a Kaggle Secret named HF_TOKEN.",
  },
  {
    title: "Select models and subjects",
    body: "In the notebook configuration cell list the uploaded subject bundles in BUNDLE_PATHS and the models to run in MODEL_KEYS (any 1–4: Qwen3 0.6B, Gemma 3 1B IT, Qwen2.5 1.5B Instruct, SmolLM2 1.7B Instruct; empty runs all four). Run the cells top to bottom.",
  },
  {
    title: "Run the experiment on Kaggle",
    body: "The notebook validates bundle hashes and pinned revisions, checks GPU/VRAM/RAM/disk, downloads and verifies each model inside Kaggle, then runs one model at a time and releases it before loading the next. Responses are saved after every question so an interrupted session resumes without duplicating completed rows.",
  },
  {
    title: "Download the results",
    body: "Run the finalise cell and download each final nexora_results_<subject>_<experiment>_<model>.jsonl (or its .zip) from Kaggle. Partial .partial.jsonl files are never accepted.",
  },
  {
    title: "Import the results",
    body: "For the matching run click Import results and select the final result JSONL for one model. Repeat for each subject bundle and model. A run stays partial until every selected model is imported; failed responses and timeouts are recorded as failures, never dropped.",
  },
];

export default function RemoteCloud() {
  const ws = useActiveWorkspaceId();
  const toast = useToast();
  const { run, busy } = useAction();
  const catalog = useLoad(() => api.get("/api/remote/models"), []);
  const summary = useLoad(() => api.get(`/api/subject-benchmarks${qs({ workspace_id: ws })}`), [ws]);
  const runs = useLoad(() => api.get(`/api/remote/runs${qs({ workspace_id: ws })}`), [ws]);

  const [form, setForm] = useState({ name: "", version_id: "", split: "test", repeats: 1, model_keys: [] as string[], record_ids: "" });
  const [prepared, setPrepared] = useState<any>(null);
  const [importTarget, setImportTarget] = useState<any>(null);
  const [fileName, setFileName] = useState("");
  const [fileText, setFileText] = useState("");
  const [importResult, setImportResult] = useState<any>(null);
  const [reading, setReading] = useState(false);

  const models = catalog.data?.models || [];
  const subjectCards = summary.data?.subjects || [];
  const versions = useMemo(() => {
    const out: any[] = [];
    for (const card of subjectCards) {
      for (const v of card.versions || []) {
        out.push({ ...v, subject: card.subject, subject_label: card.subject_name || SUBJECT_LABEL[card.subject] || card.subject });
      }
    }
    return out;
  }, [subjectCards]);
  const frozenVersions = versions.filter((v: any) => v.status === "frozen");
  const chosen = versions.find((v: any) => v.version_id === form.version_id);
  const runRows = runs.data?.runs || [];

  useEffect(() => {
    if (!form.version_id && frozenVersions[0]) {
      setForm((f) => ({ ...f, version_id: frozenVersions[0].version_id }));
    }
  }, [frozenVersions, form.version_id]);
  useEffect(() => {
    const v = versions.find((x: any) => x.version_id === form.version_id);
    if (v && !form.name) {
      setForm((f) => ({ ...f, name: `${v.subject_label} remote run ${new Date().toISOString().slice(0, 10)}` }));
    }
  }, [form.version_id, versions, form.name]);

  function toggleModel(key: string) {
    setForm((f) => ({ ...f, model_keys: f.model_keys.includes(key) ? f.model_keys.filter((k) => k !== key) : [...f.model_keys, key] }));
  }

  async function prepare() {
    const ids = form.record_ids.split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean);
    if (!form.model_keys.length) return toast("Select at least one model", true);
    if (!form.version_id) return toast("Choose a frozen dataset version", true);
    const r: any = await run(() => api.post("/api/remote/runs", {
      name: form.name, workspace_id: ws, dataset_version_id: form.version_id,
      split: form.split, model_keys: form.model_keys, record_ids: ids, repeats: form.repeats,
    }), "Bundle prepared");
    if (r) {
      setPrepared(r);
      runs.reload();
    }
  }

  function openImport(runRow: any) {
    setImportTarget(runRow);
    setFileName("");
    setFileText("");
    setImportResult(null);
  }

  async function pickFile(file: File | null) {
    if (!file) return;
    setReading(true);
    try {
      const text = await file.text();
      setFileName(`${file.name} · ${(file.size / 1024).toFixed(1)} KB`);
      setFileText(text);
    } catch (e: any) {
      toast(String(e.message || e), true);
    } finally {
      setReading(false);
    }
  }

  async function doImport() {
    if (!importTarget || !fileText) return;
    const r: any = await run(() => api.post(`/api/remote/runs/${importTarget.id}/import${qs({ workspace_id: ws })}`, {
      results_jsonl: fileText,
    }));
    if (r) {
      setImportResult(r);
      runs.reload();
      summary.reload();
    }
  }

  return (
    <>
      <PageHead
        title="Remote cloud benchmarking"
        desc="Prepare portable benchmark bundles locally, run the models on a Kaggle GPU notebook, then import the validated results. No inference endpoint is exposed and nothing is installed locally for these models."
      >
        <Badge v="local app · remote inference" tone="info" />
      </PageHead>

      <div className="note" style={{ fontSize: 14, padding: "12px 14px" }}>
        <b>Models run remotely on Kaggle. They are not installed on this computer.</b> This computer only prepares
        bundles, imports result files and evaluates the returned text. There is no local download, no Ollama or local
        model server requirement, and no laptop CPU/GPU inference for these four models.
      </div>

      <Panel tight title={`Configured remote models (${models.length})`}>
        {!catalog.data ? <Loading error={catalog.error} /> : (
          <table className="t">
            <thead><tr><th>Model</th><th>Repository</th><th>Pinned revision</th><th>Licence</th><th>Context</th><th>Access</th><th>Remote execution</th></tr></thead>
            <tbody>
              {models.map((m: any) => (
                <tr key={m.key}>
                  <td><b>{m.name}</b><div className="mono muted">{m.key}</div></td>
                  <td className="mono small">{m.repo_id}</td>
                  <td className="mono small" title={m.revision}>{m.revision.slice(0, 12)}…</td>
                  <td className="small">{m.licence}</td>
                  <td className="num">{m.context_length.toLocaleString()}</td>
                  <td><Badge v={m.gated ? "gated" : "open"} tone={m.gated ? "warn" : "ok"} /></td>
                  <td className="small">
                    <Badge v="runs on Kaggle only" tone="info" />
                    <div className="muted">not installed locally</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="note">
          These four identities are pinned to official Hugging Face commits. The notebook downloads them inside Kaggle,
          verifies the resolved revision and file hashes, and refuses substitutions. Llama 3.2 1B is excluded from this
          experiment.
        </div>
      </Panel>

      <Panel title="How to run an experiment" actions={<Badge v="7 steps" tone="info" />}>
        <ol className="small" style={{ margin: 0, paddingLeft: 20, lineHeight: 1.6 }}>
          {RUNBOOK_STEPS.map((s) => (
            <li key={s.title} style={{ marginBottom: 6 }}>
              <b>{s.title}:</b> <span className="muted">{s.body}</span>
            </li>
          ))}
        </ol>
        <div className="note" style={{ marginTop: 10, marginBottom: 0 }}>
          Notebook location: <span className="mono">remote/kaggle/nexora_remote_benchmark.ipynb</span>. Kaggle GPU quotas
          are not guaranteed; do not enable paid compute to bypass a quota. Results report Kaggle GPU performance, which
          is not Android phone performance.
        </div>
      </Panel>

      <Panel title="Prepare a remote run" actions={<Badge v={`${frozenVersions.length} frozen version(s)`} tone={frozenVersions.length ? "ok" : "warn"} />}>
        {!frozenVersions.length ? (
          <Empty title="No frozen dataset version is available">
            <p>Subject questions must be reviewed, approved for benchmarking and then frozen before they can be exported.
              See <b>Subject benchmarks</b> for approval status.</p>
          </Empty>
        ) : (
          <>
            <div className="grid cols2">
              <Field label="Frozen dataset version (one subject per bundle)">
                <select value={form.version_id} onChange={(e) => setForm({ ...form, version_id: e.target.value, name: "" })}>
                  {versions.map((v: any) => (
                    <option key={v.version_id} value={v.version_id} disabled={v.status !== "frozen"}>
                      {v.subject_label} v{v.version} — {v.approved}/{v.total} approved · {v.status}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Run name">
                <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </Field>
              <Field label="Split">
                <select value={form.split} onChange={(e) => setForm({ ...form, split: e.target.value })}>
                  {["test", "dev", "train"].map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              </Field>
              <Field label="Repeats per question">
                <input type="number" min={1} max={20} value={form.repeats}
                  onChange={(e) => setForm({ ...form, repeats: Math.max(1, Math.min(20, Number(e.target.value) || 1)) })} />
              </Field>
            </div>
            {chosen && (
              <div className="note">
                <b>{chosen.subject_label}</b> v{chosen.version}: {chosen.approved} approved of {chosen.total} questions ·
                dataset hash <span className="mono">{String(chosen.dataset_sha256 || "").slice(0, 16)}…</span>.
                {form.split === "test" && <> This exports the <b>test</b> split only.</>} For several subjects, prepare one
                bundle per subject and upload all of them to the same notebook run.
              </div>
            )}
            <Field label="Smoke-test question filter (optional)" hint="Internal or external question IDs, comma or line separated. Leave empty for the full split.">
              <textarea rows={2} value={form.record_ids} onChange={(e) => setForm({ ...form, record_ids: e.target.value })}
                placeholder="e.g. REM-001" />
            </Field>
            <div className="f">
              <span className="flabel">Models (select 1–4)</span>
              <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
                {models.map((m: any) => (
                  <label className="check" key={m.key}>
                    <input type="checkbox" checked={form.model_keys.includes(m.key)} onChange={() => toggleModel(m.key)} />
                    <span>{m.name} {m.gated && <Badge v="gated" tone="warn" />}</span>
                  </label>
                ))}
              </div>
              <small>The notebook runs the selected models one at a time on Kaggle and releases each model before loading the next. Questions are identical across the selected models for fair comparison.</small>
            </div>
            <button className="btn primary" disabled={busy || !form.name.trim() || !form.version_id || !form.model_keys.length} onClick={prepare}>
              Prepare bundle
            </button>
          </>
        )}
      </Panel>

      {prepared && (
        <Panel title="Bundle ready" actions={<button className="btn small" onClick={() => setPrepared(null)}>Dismiss</button>}>
          <div className="grid cols2">
            <div>
              <div className="muted">Questions</div><h2>{prepared.question_count}</h2>
            </div>
            <div>
              <div className="muted">Models in bundle</div>
              <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{(prepared.models || []).map((k: string) => <Badge key={k} v={k} />)}</div>
            </div>
          </div>
          <div className="muted" style={{ marginTop: 8 }}>Bundle SHA-256</div>
          <div className="mono small">{prepared.bundle_sha256}</div>
          <div className="row" style={{ marginTop: 12 }}>
            <a className="btn primary" href={`${prepared.download_url}${qs({ workspace_id: ws })}`}>Download bundle JSONL</a>
          </div>
          <div className="note">
            Upload this bundle privately to the Kaggle notebook (rename it by subject, e.g. mathematics_bundle.jsonl).
            The file contains benchmark questions and reference answers: do not add learner data and do not publish it.
            Select any 1–4 models and one or more subject bundles inside the notebook. Import each final result JSONL
            below, one per model per bundle.
          </div>
        </Panel>
      )}

      <Panel tight title={`Remote runs, bundles and imported experiments (${runRows.length})`}>
        {!runs.data ? <Loading error={runs.error} /> : !runRows.length ? (
          <Empty title="No remote runs in this workspace">Prepare a bundle from a frozen dataset version above.</Empty>
        ) : (
          <table className="t">
            <thead>
              <tr>
                <th>Run / experiment</th><th>Subject · dataset version</th><th>Status</th>
                <th className="num">Questions</th><th>Models (completed · failed · pending)</th><th>Bundle</th><th>Created</th><th />
              </tr>
            </thead>
            <tbody>
              {runRows.map((r: any) => {
                const counts = r.model_counts || {
                  completed: r.models.filter((m: any) => modelState(m) === "completed").length,
                  failed: r.models.filter((m: any) => modelState(m) === "failed").length,
                  pending: r.models.filter((m: any) => modelState(m) === "pending").length,
                  total: r.models.length,
                };
                return (
                  <tr key={r.id}>
                    <td><b>{r.name}</b><div className="mono muted">{r.id}</div></td>
                    <td className="small">
                      <Badge v={r.subject_name || r.subject || "unspecified"} tone={r.subject ? "info" : undefined} />
                      <div style={{ marginTop: 4 }}>{r.dataset?.name || "—"}{r.dataset?.version ? ` · v${r.dataset.version}` : ""}</div>
                      <div className="mono muted">{r.dataset?.version_id || r.dataset_version_id}</div>
                    </td>
                    <td>
                      <Badge v={r.status} />
                      <div className="muted small" style={{ marginTop: 4 }}>{r.split} split · {r.repeats}×</div>
                    </td>
                    <td className="num">{r.bundle?.question_count ?? "—"}</td>
                    <td className="small">
                      {r.models.map((m: any) => {
                        const state = modelState(m);
                        return (
                          <div key={m.key} style={{ marginBottom: 4 }}>
                            <b>{m.name || m.key}</b>{" "}
                            <Badge v={state === "failed" ? `failed (${m.imported?.runtime_failures ?? "?"})` : state} tone={stateTone(state)} />
                            {importedAt(m) ? <span className="muted"> · {fmt.date(importedAt(m))}</span> : null}
                          </div>
                        );
                      })}
                      <div className="muted">
                        {counts.completed} completed · {counts.failed} failed · {counts.pending} pending
                      </div>
                    </td>
                    <td className="mono small">
                      {r.bundle?.sha256 ? <span title={r.bundle.sha256}>{r.bundle.sha256.slice(0, 12)}…</span> : "—"}
                      {r.bundle?.id ? <div className="muted">{r.bundle.id}</div> : null}
                    </td>
                    <td className="small">{fmt.date(r.created_at)}</td>
                    <td>
                      <div className="row">
                        <a className="btn small" href={`/api/remote/runs/${r.id}/bundle${qs({ workspace_id: ws })}`}>Bundle</a>
                        <button className="btn small primary" disabled={busy} onClick={() => openImport(r)}>Import results</button>
                        <a className="btn small" href={`/experiments/${r.id}`}>Open</a>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Panel>

      {importTarget && (
        <Modal
          title={`Import results · ${importTarget.name}`}
          onClose={() => setImportTarget(null)}
          footer={
            <>
              <button className="btn" onClick={() => setImportTarget(null)}>Close</button>
              <button className="btn primary" disabled={busy || reading || !fileText || !!importResult} onClick={doImport}>Import</button>
            </>
          }
        >
          {!importResult ? (
            <>
              <div className="note">
                Upload the final result JSONL produced by the notebook for one model on this run's subject bundle.
                A resumable <span className="mono">.partial.jsonl</span> file is not accepted; use one of the final
                <span className="mono"> nexora_results_*.jsonl </span> files that include the runtime manifest.
              </div>
              <Field label="Result file" hint={fileName || "Nexora results JSONL"} >
                <input type="file" accept=".jsonl,.json,.txt,application/x-ndjson" disabled={reading}
                  onChange={(e) => pickFile(e.target.files?.[0] || null)} />
              </Field>
              <div className="muted small">
                The importer rejects files that do not match this run's bundle, dataset or experiment, incomplete
                question coverage, duplicate rows, unknown models or revisions, invalid metrics and fabricated
                <span className="mono"> real_inference </span> flags. Nothing is stored unless the whole file validates.
                Import one file per model; the run becomes complete only after every selected model is imported.
              </div>
            </>
          ) : (
            <>
              <h3 style={{ marginTop: 0 }}>{importResult.model} imported</h3>
              <div className="grid cols2">
                <div><div className="muted">Responses</div><h2>{importResult.imported_responses}</h2></div>
                <div><div className="muted">Runtime failures</div><h2>{importResult.runtime_failures}</h2></div>
                <div><div className="muted">Evaluation failures</div><h2>{importResult.evaluation_failures}</h2></div>
                <div><div className="muted">Run status</div><h2><Badge v={importResult.status} /></h2></div>
                <div><div className="muted">Models imported</div><h2>{importResult.models_imported}/{importResult.models_total}</h2></div>
              </div>
              <div className="note">{importResult.note}</div>
              <div className="row">
                <a className="btn primary" href={`/experiments/${importResult.experiment_id}`}>Open experiment results</a>
                <button className="btn" onClick={() => setImportTarget(null)}>Done</button>
              </div>
            </>
          )}
        </Modal>
      )}
    </>
  );
}
