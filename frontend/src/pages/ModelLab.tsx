import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Badge, Empty, Field, Loading, Modal, PageHead, Panel, Tabs, fmt, useAction, useLoad } from "../components/ui";

const PARAM_HELP: Record<string, string> = {
  temperature: "Randomness. 0–0.3 for exam answers; higher for creative text.",
  top_p: "Nucleus sampling: keep the most likely tokens up to this probability mass.",
  top_k: "Sample only from the k most likely tokens (llama.cpp / Ollama).",
  max_tokens: "Maximum tokens to generate per answer.",
  n_ctx: "Context window. Larger uses more RAM (KV cache).",
  repeat_penalty: "Discourages repetition; 1.0 = off.",
  seed: "Fixed seed for reproducibility where the runtime supports it.",
  threads: "CPU threads (blank = runtime default).",
  n_gpu_layers: "Layers offloaded to GPU (needs a GPU-enabled llama.cpp build).",
  batch_size: "Prompt-processing batch size.",
};

export function GenerationForm({ value, onChange }: { value: any; onChange: (v: any) => void }) {
  return (
    <div className="grid3">
      {Object.keys(PARAM_HELP).map((k) => (
        <Field key={k} label={k} hint={PARAM_HELP[k]}>
          <input type="number" step="any" value={value?.[k] ?? ""} onChange={(e) => onChange({ ...value, [k]: e.target.value === "" ? null : Number(e.target.value) })} />
        </Field>
      ))}
    </div>
  );
}

export default function ModelLab() {
  const { data: models, error, reload } = useLoad(() => api.get("/api/models"));
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const { busy, run } = useAction();
  return (
    <>
      <PageHead title="Model Laboratory" desc="Register, inspect, load and test models. A model is confirmed to run only after a successful load and test prompt — a successful download proves nothing about compatibility.">
        <button className="btn" onClick={() => run(() => api.post("/api/models/unload"), "Unloaded")} disabled={busy}>Unload resident model</button>
        <Link className="btn" to="/downloads">Discover & download</Link>
        <button className="btn primary" onClick={() => setAdding(true)}>Add model</button>
      </PageHead>
      <Panel tight title={`Models (${models?.length ?? 0})`}>
        {!models ? <Loading error={error} /> : !models.length ? <Empty title="No models registered">Import a local .gguf file, download one, or connect Ollama.</Empty> : (
          <table className="t">
            <thead><tr><th>Name</th><th>Runtime</th><th>Arch</th><th className="num">Params</th><th>Quant</th><th className="num">Size</th><th className="num">Ctx</th><th>Fit on this PC</th><th>Installation / verification</th><th>Licence</th></tr></thead>
            <tbody>
              {models.map((m: any) => (
                <tr key={m.id} className="click" onClick={() => setOpen(m.id)}>
                  <td>{m.name} {m.loaded && <Badge v="loaded" tone="info" />}<div className="muted small">{m.repo_id || m.remote_model_name || m.files?.[0]?.filename}</div></td>
                  <td>{m.runtime === "mock" ? <Badge v="dry-run" tone="warn" /> : m.runtime}</td>
                  <td>{m.architecture || "—"}</td>
                  <td className="num">{fmt.params(m.parameter_count)}</td>
                  <td>{m.quantization || "—"}</td>
                  <td className="num">{fmt.mb(m.size_bytes)}</td>
                  <td className="num">{m.context_length || "—"}</td>
                  <td>{m.compatibility?.verdict ? <><Badge v={m.compatibility.verdict} /> <span className="small muted">~{m.compatibility.estimated_ram_mb} MB</span></> : "—"}</td>
                  <td><Badge v={m.installation_state || "unknown"} /> <Badge v={m.verification_status} /></td>
                  <td className="small">{m.licence || <span className="muted">unknown</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
      {adding && <AddModel onClose={() => (setAdding(false), reload())} />}
      {open && <ModelDetail id={open} onClose={() => (setOpen(null), reload())} />}
    </>
  );
}

function AddModel({ onClose }: { onClose: () => void }) {
  const [tab, setTab] = useState("local");
  const [path, setPath] = useState("");
  const [name, setName] = useState("");
  const [remote, setRemote] = useState("");
  const [prov, setProv] = useState("");
  const { data: ollama } = useLoad(() => (tab === "ollama" ? api.get("/api/models/ollama/available") : Promise.resolve(null)), [tab]);
  const { data: providers } = useLoad(() => api.get("/api/providers"));
  const { busy, run } = useAction();
  return (
    <Modal title="Add model" onClose={onClose}>
      <Tabs tabs={[{ id: "local", label: "Local GGUF file" }, { id: "ollama", label: "Ollama" }, { id: "openai", label: "OpenAI-compatible endpoint" }, { id: "dry", label: "Dry-run placeholder" }]} value={tab} onChange={setTab} />
      {tab === "local" && (
        <>
          <div className="note">The file is registered where it is (not copied). Only metadata is read from the GGUF header; nothing inside the file is executed. Its SHA-256 is recorded.</div>
          <Field label="Absolute path to .gguf file"><input value={path} onChange={(e) => setPath(e.target.value)} placeholder="D:\Models\qwen2.5-1.5b-instruct-q4_k_m.gguf" /></Field>
          <Field label="Display name (optional)"><input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <button className="btn primary" disabled={!path || busy} onClick={() => run(() => api.post("/api/models/import", { path, name: name || null }), "Model registered").then((r) => r && onClose())}>Import</button>
        </>
      )}
      {tab === "ollama" && (
        <>
          {ollama && !ollama.ok && <div className="note warn">{ollama.error}</div>}
          <Field label="Ollama model">
            <select value={remote} onChange={(e) => setRemote(e.target.value)}>
              <option value="">Select…</option>
              {ollama?.models?.map((m: any) => <option key={m.name} value={m.name}>{m.name} ({fmt.mb(m.size)})</option>)}
            </select>
          </Field>
          <div className="note small">Memory (RSS) cannot be measured for Ollama-served models; timings come from Ollama's own counters.</div>
          <button className="btn primary" disabled={!remote || busy} onClick={() => run(() => api.post("/api/models/register-remote", { runtime: "ollama", name: remote, remote_model_name: remote }), "Registered").then((r) => r && onClose())}>Register</button>
        </>
      )}
      {tab === "openai" && (
        <>
          <div className="note">Use an endpoint configured in Settings → AI providers (e.g. a local LM Studio or vLLM server). Endpoints that are not on this computer are external: benchmark questions will be sent there.</div>
          <Field label="Provider endpoint">
            <select value={prov} onChange={(e) => setProv(e.target.value)}>
              <option value="">Select…</option>
              {providers?.filter((p: any) => p.kind === "openai_compat").map((p: any) => <option key={p.id} value={p.id}>{p.name} — {p.base_url} {p.is_external ? "(external)" : "(local)"}</option>)}
            </select>
          </Field>
          <Field label="Model name at that endpoint"><input value={remote} onChange={(e) => setRemote(e.target.value)} /></Field>
          <button className="btn primary" disabled={!prov || !remote || busy} onClick={() => run(() => api.post("/api/models/register-remote", { runtime: "openai_compat", name: remote, remote_model_name: remote, provider_config_id: prov }), "Registered").then((r) => r && onClose())}>Register</button>
        </>
      )}
      {tab === "dry" && (
        <>
          <div className="note warn">A dry-run placeholder is not a language model. It returns fixed text so you can test benchmarks, marking and reports end-to-end. Its results are labelled and excluded from leaderboards.</div>
          <Field label="Name"><input value={name} onChange={(e) => setName(e.target.value)} placeholder="Dry run" /></Field>
          <button className="btn" disabled={busy} onClick={() => run(() => api.post("/api/models/register-remote", { runtime: "mock", name: name || "Dry run", remote_model_name: "dry-run" }), "Registered").then((r) => r && onClose())}>Add dry-run model</button>
        </>
      )}
    </Modal>
  );
}

function ModelDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const { data: m, error, reload } = useLoad(() => api.get(`/api/models/${id}`), [id]);
  const { data: settings } = useLoad(() => api.get("/api/settings"));
  const [tab, setTab] = useState("info");
  const [prompt, setPrompt] = useState("Explain photosynthesis in two sentences for a Form 2 learner.");
  const [gen, setGen] = useState<any>(null);
  const [out, setOut] = useState<any>(null);
  const [logs, setLogs] = useState("");
  const [profileName, setProfileName] = useState("");
  const [externalConsent, setExternalConsent] = useState(false);
  const { busy, run } = useAction();
  if (!m) return <Modal title="Model" onClose={onClose}><Loading error={error} /></Modal>;
  const g = gen ?? settings?.generation_defaults;
  const c = m.compatibility || {};
  return (
    <Modal title={<>{m.name} <Badge v={m.verification_status} /></>} onClose={onClose} footer={
      <>
        <button className="btn danger" disabled={busy} onClick={() => confirm("Remove this model from the registry?" + (m.files?.some((f: any) => f.managed) ? " The downloaded file in the managed models folder will also be deleted." : " The file on disk is kept.")) && run(() => api.post(`/api/models/${id}/delete`, { delete_file: true }), "Removed").then(onClose)}>Delete</button>
        <span className="spacer" />
        <button className="btn" disabled={busy} onClick={() => run(() => api.post(`/api/models/${id}/recheck`), "Re-checked integrity and fit").then(reload)}>Re-check integrity &amp; fit</button>
        {m.runtime === "llamacpp_server" && <button className="btn" disabled={busy} onClick={() => run(async () => { const r = await api.post(`/api/models/${id}/load`, { generation: g }); if (!r.ok) throw new Error(r.error); return r; }, "Loaded").then(reload)}>Load</button>}
      </>
    }>
      <Tabs tabs={[{ id: "info", label: "Information" }, { id: "test", label: "Test prompt & settings" }, { id: "logs", label: "Execution log" }]} value={tab} onChange={(t) => { setTab(t); if (t === "logs") api.get(`/api/models/${id}/logs`).then((r) => setLogs(r.log)); }} />
      {tab === "info" && (
        <div className="grid2">
          <dl className="kv">
            {[["Publisher", m.publisher], ["Source", m.source_type], ["Repository", m.repo_id], ["URL", m.source_url], ["Architecture", m.architecture], ["Parameters", fmt.params(m.parameter_count)], ["Format", m.file_format], ["Quantization", m.quantization], ["Context length", m.context_length], ["Licence", m.licence || "unknown"], ["Version", m.version], ["Installed", fmt.date(m.installed_at)], ["Installation", m.installation_state || "—"], ["File integrity", m.integrity || "—"], ["Runtime check", m.verification_status], ["Chat template", m.gguf_metadata?.has_chat_template === undefined ? "—" : m.gguf_metadata.has_chat_template ? "yes" : "no (responses may be poor)"], ["Notes", m.notes]].map(([k, v]) => (
              <Fragment key={String(k)}><dt>{k}</dt><dd>{v ?? "—"}</dd></Fragment>
            ))}
          </dl>
          <div>
            <h3 style={{ marginTop: 0 }}>Fit estimate</h3>
            {c.verdict ? (
              <dl className="kv">
                <dt>Verdict</dt><dd><Badge v={c.verdict} /></dd>
                <dt>Estimated RAM</dt><dd>{c.estimated_ram_mb} MB (weights {c.weights_mb} + KV {c.kv_cache_mb ?? "?"} @ ctx {c.n_ctx})</dd>
                <dt>Available now</dt><dd>{c.ram_available_mb} of {c.ram_total_mb} MB</dd>
                <dt>Note</dt><dd className="small muted">{c.note}</dd>
              </dl>
            ) : <span className="muted">Not available for this runtime.</span>}
            <h3>Files</h3>
            {m.files.map((f: any) => (
              <div key={f.id} className="small" style={{ marginBottom: 6 }}>
                <span className="mono">{f.path}</span> <Badge v={f.status} /> <Badge v={f.integrity} /> {f.managed ? <Badge v="managed" tone="info" /> : <Badge v="registered in place" />}
                <div className="muted">sha256 <span className="mono">{f.sha256 || "—"}</span>{f.expected_sha256 && ` · source checksum ${f.expected_sha256 === f.sha256 ? "matches" : "MISMATCH"}`}{!f.expected_sha256 && " · no authoritative source checksum recorded"}</div>
              </div>
            ))}
          </div>
        </div>
      )}
      {tab === "test" && (
        <>
          {m.runtime === "llamacpp_server" && !settings?.llama_server_path && <div className="note warn">Set the path to llama.cpp's <code>llama-server</code> executable in Settings first.</div>}
          <Field label="Prompt"><textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} /></Field>
          <GenerationForm value={g} onChange={setGen} />
          {m.is_external && (!settings?.external_ai_enabled
            ? <div className="note warn small">This model is hosted externally{m.provider_name ? ` (${m.provider_name} at ${m.provider_base_url || "an external service"})` : ""}, but external AI is disabled in Settings. Nothing can be sent until you enable it.</div>
            : (
              <label className="check">
                <input type="checkbox" checked={externalConsent} onChange={(e) => setExternalConsent(e.target.checked)} />
                <span className="err">This model is hosted externally{m.provider_name ? ` (${m.provider_name} at ${m.provider_base_url || "an external service"})` : ""}. The test prompt will be sent there. I confirm this per-run transmission.</span>
              </label>
            ))}
          <div className="row">
            <button className="btn primary" disabled={busy || (m.is_external && (!settings?.external_ai_enabled || !externalConsent))} onClick={() => run(() => api.post(`/api/models/${id}/test`, { prompt, generation: g, external_consent: externalConsent }).then(setOut)).then(reload)}>Run test prompt</button>
            <span className="spacer" />
            <input placeholder="Profile name" value={profileName} onChange={(e) => setProfileName(e.target.value)} style={{ width: 200 }} />
            <button className="btn" disabled={!profileName || busy} onClick={() => run(() => api.post("/api/models/profiles", { name: profileName, model_id: id, params: g }), "Saved as experiment profile")}>Save settings as profile</button>
          </div>
          {out && (out.ok ? (
            <>
              <div className="row small muted" style={{ margin: "10px 0 6px" }}>
                {out.load_time_ms && <span>load {fmt.n(out.load_time_ms, 0)} ms</span>}<span>TTFT {fmt.n(out.ttft_ms, 0)} ms</span><span>total {fmt.n(out.latency_ms, 0)} ms</span>
                <span>{out.tokens ?? "?"} tokens ({out.token_count_method})</span><span>{fmt.n(out.tokens_per_s)} tok/s</span><span>peak RSS {fmt.n(out.peak_rss_mb, 0)} MB</span>
              </div>
              <pre className="text">{out.text}</pre>
            </>
          ) : <div className="note bad">{out.error}</div>)}
        </>
      )}
      {tab === "logs" && <pre className="text">{logs || "No log yet (logs are written when llama-server is loaded)."}</pre>}
    </Modal>
  );
}
