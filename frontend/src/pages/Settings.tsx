import { useState } from "react";
import { api } from "../api";
import { Badge, Empty, Field, FolderPicker, Loading, Modal, PageHead, Panel, useAction, useLoad } from "../components/ui";
import { GenerationForm } from "./ModelLab";

export default function Settings() {
  const { data: s, error, reload } = useLoad(() => api.get("/api/settings"));
  const { data: providers, reload: reloadProviders } = useLoad(() => api.get("/api/providers"));
  const { data: hfTok, reload: reloadTok } = useLoad(() => api.get("/api/secrets/huggingface_token"));
  const [p, setP] = useState<any>(null);
  const [edit, setEdit] = useState<any>(null);
  const [tok, setTok] = useState("");
  const [newRoot, setNewRoot] = useState("");
  const { busy, run } = useAction();
  if (!s) return <Loading error={error} />;
  const v = p ?? s;
  const set = (k: string, val: any) => setP({ ...v, [k]: val });
  const save = (patch: any) => run(() => api.put("/api/settings", patch), "Settings saved").then(() => (setP(null), reload()));
  const addRoot = () => run(() => api.post("/api/documents/roots", { root: newRoot }), "Folder permitted for scanning").then(() => (setNewRoot(""), reload()));
  const removeRoot = (r: string) => run(() => api.del(`/api/documents/roots?root=${encodeURIComponent(r)}`), "Folder removed from permitted roots (existing documents are kept)").then(reload);

  return (
    <>
      <PageHead title="Settings" desc="Local paths, AI providers and privacy controls. API keys are kept in the Windows Credential Manager (or EVAL_SECRET_* environment variables) — never in the database, settings file or logs.">
        <button className="btn" disabled={busy} onClick={() => run(() => api.post("/api/system/backup"), "Database backed up to data/backups")}>Back up database</button>
      </PageHead>
      <div className="grid2">
        <Panel title="Runtimes & tools">
          <Field label="llama.cpp llama-server executable" hint="Download a llama.cpp release for Windows from github.com/ggml-org/llama.cpp/releases and point this at llama-server.exe. It is the only program the app runs for local GGUF models."><input value={v.llama_server_path} onChange={(e) => set("llama_server_path", e.target.value)} placeholder="C:\tools\llama.cpp\llama-server.exe" /></Field>
          <Field label="Ollama URL"><input value={v.ollama_url} onChange={(e) => set("ollama_url", e.target.value)} /></Field>
          <Field label="Tesseract executable (OCR for scanned PDFs)" hint="Blank = search PATH."><input value={v.tesseract_path} onChange={(e) => set("tesseract_path", e.target.value)} placeholder="C:\Program Files\Tesseract-OCR\tesseract.exe" /></Field>
          <label className="check"><input type="checkbox" checked={v.ocr_enabled} onChange={(e) => set("ocr_enabled", e.target.checked)} /> OCR pages without a text layer</label>
          <Field label="adb executable (Android platform-tools)" hint="Blank = search PATH."><input value={v.adb_path} onChange={(e) => set("adb_path", e.target.value)} /></Field>
          <Field label="Managed models folder" hint="Downloads go here. Blank = Eval Lab\data\models."><input value={v.models_dir} onChange={(e) => set("models_dir", e.target.value)} /></Field>
          <Field label="Default request timeout (s)"><input type="number" value={v.default_request_timeout_s} onChange={(e) => set("default_request_timeout_s", Number(e.target.value))} /></Field>
          <button className="btn primary" disabled={!p || busy} onClick={() => save({ llama_server_path: v.llama_server_path, ollama_url: v.ollama_url, tesseract_path: v.tesseract_path, ocr_enabled: v.ocr_enabled, adb_path: v.adb_path, models_dir: v.models_dir, default_request_timeout_s: v.default_request_timeout_s })}>Save</button>
        </Panel>

        <Panel title="Privacy & permissions">
          <label className="check"><input type="checkbox" checked={v.external_ai_enabled} onChange={(e) => set("external_ai_enabled", e.target.checked)} />
            <span><b>Allow sending content to external AI providers.</b><br /><span className="small muted">When enabled, only question-level excerpts are sent (never whole documents), and only for documents whose provenance record says external processing is permitted. Local providers (127.0.0.1 / localhost) are not affected by this switch.</span></span>
          </label>
          <Field label="Local processing of documents with unclear permission">
            <select value={v.local_permission_policy} onChange={(e) => set("local_permission_policy", e.target.value)}>
              <option value="flag">Allow for private local research, flag outputs (default)</option>
              <option value="strict">Block until permission is recorded</option>
            </select>
          </Field>
          <label className="check"><input type="checkbox" checked={v.huggingface_enabled} onChange={(e) => set("huggingface_enabled", e.target.checked)} /> Enable Hugging Face model discovery (internet)</label>
          <Field label="Hugging Face token (optional, for gated models)" hint={hfTok?.configured ? `Configured · stored in ${hfTok.store}` : "Not configured"}>
            <div className="row" style={{ flexWrap: "nowrap" }}>
              <input type="password" value={tok} onChange={(e) => setTok(e.target.value)} autoComplete="off" />
              <button className="btn" disabled={!tok || busy} onClick={() => run(() => api.put("/api/secrets/huggingface_token", { value: tok }), "Token stored").then(() => (setTok(""), reloadTok()))}>Store</button>
              {hfTok?.configured && <button className="btn danger" onClick={() => run(() => api.del("/api/secrets/huggingface_token"), "Token removed").then(reloadTok)}>Remove</button>}
            </div>
          </Field>
          <div className="small muted" style={{ marginBottom: 8 }}>Server: http://{s.host}:{s.port} — bound to this computer only{s.allow_lan ? " (LAN access ENABLED)" : ""}.</div>
          <button className="btn primary" disabled={!p || busy} onClick={() => save({ external_ai_enabled: v.external_ai_enabled, local_permission_policy: v.local_permission_policy, huggingface_enabled: v.huggingface_enabled })}>Save</button>
        </Panel>
      </div>

      <Panel title="Permitted document folders">
        <div className="note small">Scanning is limited to folders explicitly permitted here. Paths are resolved before use; symlinks and <code>..</code> cannot widen access, and the application's own folder is refused. Removing a folder never deletes catalogued documents.</div>
        <Field label="Add a folder" hint="Absolute path. The folder must exist and be readable.">
          <FolderPicker value={newRoot} onChange={setNewRoot} />
        </Field>
        <div className="row" style={{ marginBottom: 10 }}>
          <button className="btn primary" disabled={!newRoot || busy} onClick={addRoot}>Permit folder</button>
        </div>
        {!(v.document_roots || []).length ? <Empty title="No permitted folders">Add a study-materials folder above, then scan it in Document Library.</Empty> : (
          <table className="t">
            <tbody>
              {(v.document_roots || []).map((r: string) => (
                <tr key={r}>
                  <td className="mono small">{r}</td>
                  <td style={{ width: 110 }}><button className="btn small danger" disabled={busy} onClick={() => removeRoot(r)}>Remove</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>

      <Panel title="AI providers" actions={<button className="btn small primary" onClick={() => setEdit({ kind: "openai_compat", name: "", base_url: "", model_name: "", timeout_s: 120, max_tokens: 2048, temperature: 0, max_retries: 2, extra: {} })}>Add provider</button>}>
        <div className="note small">Providers are used for three separate roles. The judge must be independent of the models being tested and is never allowed to change answer keys. Any OpenAI-compatible API works (OpenAI, OpenRouter, Together, Groq, a local LM Studio/vLLM/llama-server, …); Ollama is supported natively.</div>
        {!providers?.length ? <Empty title="No providers configured">Without providers, everything still works except AI drafting and AI judging (subjective answers then wait for human marking).</Empty> : (
          <table className="t">
            <thead><tr><th>Name</th><th>Kind</th><th>Endpoint</th><th>Model</th><th>Where</th><th>Key</th><th /></tr></thead>
            <tbody>
              {providers.map((x: any) => (
                <tr key={x.id}>
                  <td>{x.name}</td><td>{x.kind}</td><td className="small mono">{x.base_url || "—"}</td><td>{x.model_name}</td>
                  <td>{x.is_external ? <Badge v="external" tone="warn" /> : <Badge v="local" tone="ok" />}</td>
                  <td>{x.api_key_configured ? <Badge v="stored" tone="ok" /> : <span className="muted small">none</span>}</td>
                  <td className="row">
                    <button className="btn small" disabled={busy} onClick={() => run(async () => { const r = await api.post(`/api/providers/${x.id}/test`); if (!r.ok) throw new Error(r.error); return r; }, "Provider responded")}>Test</button>
                    <button className="btn small" onClick={() => setEdit(x)}>Edit</button>
                    <button className="btn small danger" onClick={() => confirm(`Delete provider ${x.name}?`) && run(() => api.del(`/api/providers/${x.id}`)).then(() => (reloadProviders(), reload()))}>Delete</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <h3>Roles</h3>
        <div className="grid2">
          {[["generator_provider_id", "Question generator"], ["reference_provider_id", "Reference answer & rubric drafter"], ["judge_provider_id", "Evaluation judge"], ["second_judge_provider_id", "Second judge (optional)"]].map(([k, l]) => (
            <Field key={k} label={l}>
              <select value={v[k] ?? ""} onChange={(e) => set(k, e.target.value || null)}>
                <option value="">Not set</option>
                {providers?.map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select>
            </Field>
          ))}
        </div>
        <Field label="Judge disagreement threshold" hint="Fraction of the question's marks; larger gaps between the two judges are flagged for human adjudication."><input type="number" step="0.05" value={v.judge_disagreement_threshold} onChange={(e) => set("judge_disagreement_threshold", Number(e.target.value))} style={{ maxWidth: 140 }} /></Field>
        <button className="btn primary" disabled={!p || busy} onClick={() => save({ generator_provider_id: v.generator_provider_id, reference_provider_id: v.reference_provider_id, judge_provider_id: v.judge_provider_id, second_judge_provider_id: v.second_judge_provider_id, judge_disagreement_threshold: v.judge_disagreement_threshold })}>Save roles</button>
      </Panel>

      <Panel title="Default generation settings (used by new experiments and test prompts)">
        <GenerationForm value={v.generation_defaults} onChange={(g) => set("generation_defaults", g)} />
        <button className="btn primary" disabled={!p || busy} onClick={() => save({ generation_defaults: v.generation_defaults })}>Save</button>
      </Panel>
      {edit && <ProviderEditor value={edit} onClose={() => (setEdit(null), reloadProviders())} />}
    </>
  );
}

function ProviderEditor({ value, onClose }: { value: any; onClose: () => void }) {
  const [f, setF] = useState<any>({ ...value, api_key: "" });
  const { busy, run } = useAction();
  return (
    <Modal title={value.id ? `Edit ${value.name}` : "Add AI provider"} onClose={onClose} footer={
      <button className="btn primary" disabled={!f.name || busy} onClick={() => run(() => (value.id ? api.put(`/api/providers/${value.id}`, { ...f, api_key: f.api_key || null }) : api.post("/api/providers", { ...f, api_key: f.api_key || null })), "Saved").then((r) => r && onClose())}>Save</button>
    }>
      <div className="grid2">
        <Field label="Name"><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="GPT judge" /></Field>
        <Field label="Kind">
          <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value, ...(e.target.value === "anthropic" ? { model_name: f.model_name || "claude-opus-5-5", base_url: "", timeout_s: Math.max(f.timeout_s || 0, 600), extra: { effort: "medium", ...(f.extra || {}) } } : {}) })}>
            <option value="anthropic">Claude (Anthropic API, paid)</option><option value="openai_compat">OpenAI-compatible API</option><option value="ollama">Ollama (local)</option><option value="mock">Dry-run (testing only)</option>
          </select>
        </Field>
        {f.kind === "anthropic" && <Field label="Effort" hint="Thinking depth. Higher = more accurate and more expensive."><select value={f.extra?.effort || "medium"} onChange={(e) => setF({ ...f, extra: { ...(f.extra || {}), effort: e.target.value } })}><option>low</option><option>medium</option><option>high</option><option>xhigh</option></select></Field>}
        {f.kind !== "anthropic" && <Field label="Base URL" hint={f.kind === "openai_compat" ? "e.g. https://api.openai.com/v1 or http://127.0.0.1:1234/v1" : "Blank = Ollama URL from settings"}><input value={f.base_url ?? ""} onChange={(e) => setF({ ...f, base_url: e.target.value })} /></Field>}
        <Field label="Model name"><input value={f.model_name ?? ""} onChange={(e) => setF({ ...f, model_name: e.target.value })} /></Field>
        <Field label="API key" hint={value.api_key_configured ? "A key is stored. Leave blank to keep it." : "Stored in the OS secret store; never shown again."}><input type="password" autoComplete="off" value={f.api_key} onChange={(e) => setF({ ...f, api_key: e.target.value })} /></Field>
        <Field label="Timeout (s)"><input type="number" value={f.timeout_s} onChange={(e) => setF({ ...f, timeout_s: Number(e.target.value) })} /></Field>
        <Field label="Max tokens"><input type="number" value={f.max_tokens} onChange={(e) => setF({ ...f, max_tokens: Number(e.target.value) })} /></Field>
        {f.kind !== "anthropic" && <Field label="Temperature"><input type="number" step="0.1" value={f.temperature} onChange={(e) => setF({ ...f, temperature: Number(e.target.value) })} /></Field>}
        <Field label="Retries"><input type="number" value={f.max_retries} onChange={(e) => setF({ ...f, max_retries: Number(e.target.value) })} /></Field>
      </div>
      {f.kind === "anthropic" && <div className="note small">Claude is an external, paid service: every request sends the prompt (including document passages) to Anthropic and is billed per token. Get a key at console.anthropic.com → API keys. The key is stored in the Windows secret store. If you leave it blank, the ANTHROPIC_API_KEY environment variable is used.</div>}
      <div className="small muted">Whether a provider is external is decided from its URL: anything other than 127.0.0.1/localhost is treated as external.</div>
    </Modal>
  );
}
