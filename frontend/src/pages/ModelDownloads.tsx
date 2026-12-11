import { useState } from "react";
import { api } from "../api";
import { Badge, Empty, Field, Loading, Modal, PageHead, Panel, Progress, Tabs, fmt, useAction, useLoad, useToast } from "../components/ui";

export default function ModelDownloads() {
  const [tab, setTab] = useState("hf");
  return (
    <>
      <PageHead title="Model Downloads" desc="Discover models on Hugging Face or download a .gguf file from a direct link. Only model weight files are downloaded — never scripts or other repository code. Internet is needed only here." />
      <Tabs tabs={[{ id: "hf", label: "Hugging Face" }, { id: "url", label: "Direct URL" }, { id: "jobs", label: "Downloads" }]} value={tab} onChange={setTab} />
      {tab === "hf" && <HuggingFace onStarted={() => setTab("jobs")} />}
      {tab === "url" && <DirectUrl onStarted={() => setTab("jobs")} />}
      {tab === "jobs" && <Downloads />}
    </>
  );
}

function HuggingFace({ onStarted }: { onStarted: () => void }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<any>(null);
  const [details, setDetails] = useState<any>(null);
  const { busy, run } = useAction();
  return (
    <div className="split">
      <Panel title="Search">
        <form className="row" style={{ flexWrap: "nowrap", marginBottom: 10 }} onSubmit={(e) => (e.preventDefault(), run(() => api.get(`/api/models/hf/search?q=${encodeURIComponent(q)}`).then(setResults)))}>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. qwen2.5 1.5b instruct gguf, phi-3 mini, gemma 2b" />
          <button className="btn primary" disabled={!q || busy}>Search</button>
        </form>
        {results && !results.ok && <div className="note bad">{results.error}</div>}
        {results?.results?.length === 0 && <Empty title="No results" />}
        {results?.results?.length > 0 && (
          <div className="scroll">
            <table className="t">
              <thead><tr><th>Repository</th><th className="num">Downloads</th><th>Licence</th><th /></tr></thead>
              <tbody>
                {results.results.map((r: any) => (
                  <tr key={r.repo_id} className={`click ${details?.repo_id === r.repo_id ? "sel" : ""}`} onClick={() => run(() => api.get(`/api/models/hf/details?repo_id=${encodeURIComponent(r.repo_id)}`).then(setDetails))}>
                    <td>{r.repo_id}<div className="muted small">{r.pipeline_tag || ""} {r.has_gguf ? "· GGUF" : ""}</div></td>
                    <td className="num">{r.downloads?.toLocaleString()}</td>
                    <td className="small">{r.licence || "—"}</td>
                    <td><Badge v="discoverable" tone="info" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
      <Panel title={details?.repo_id || "Model details"}>
        {!details ? <Empty title="Select a repository">Files, sizes, quantizations, licence and a fit estimate for this computer are shown here.</Empty> : !details.ok ? <div className="note bad">{details.error}</div> : (
          <>
            <dl className="kv" style={{ marginBottom: 10 }}>
              <dt>Licence</dt><dd>{details.licence || <span className="err">unknown — check the model card</span>}</dd>
              <dt>Architecture</dt><dd>{details.architecture || "—"}</dd>
              <dt>Parameters</dt><dd>{fmt.params(details.parameter_count)}</dd>
              <dt>Context</dt><dd>{details.context_length || "—"}</dd>
              <dt>Base model</dt><dd>{Array.isArray(details.base_model) ? details.base_model.join(", ") : details.base_model || "—"}</dd>
              <dt>Gated</dt><dd>{String(details.gated ?? false)}</dd>
              <dt>Model card</dt><dd><a href={details.card_url} target="_blank" rel="noreferrer">{details.card_url}</a></dd>
            </dl>
            <div className="note small">{details.note}</div>
            <table className="t">
              <thead><tr><th>File</th><th>Quant</th><th className="num">Size</th><th>Fit</th><th /></tr></thead>
              <tbody>
                {details.files.map((f: any) => (
                  <tr key={f.filename}>
                    <td className="small">{f.filename}{f.split_part && <div><Badge v="split file — download all parts" tone="warn" /></div>}</td>
                    <td>{f.quantization || "—"}</td>
                    <td className="num">{fmt.gb(f.size_bytes)}</td>
                    <td>{f.support !== "supported_format" ? <Badge v="unsupported format" tone="bad" /> : f.fit ? <Badge v={f.fit.verdict} /> : "—"}</td>
                    <td>{f.support === "supported_format" && (
                      <button className="btn small" disabled={busy} onClick={() => run(() => api.post("/api/models/download", {
                        repo_id: details.repo_id, filename: f.filename, revision: details.revision, sha256: f.sha256, size_bytes: f.size_bytes,
                        licence: details.licence, name: `${details.repo_id.split("/")[1]} ${f.quantization || ""}`.trim(),
                      }), "Download started").then((r) => r && onStarted())}>Download</button>
                    )}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </Panel>
    </div>
  );
}

function DirectUrl({ onStarted }: { onStarted: () => void }) {
  const [f, setF] = useState({ url: "", sha256: "", name: "", licence: "" });
  const { busy, run } = useAction();
  return (
    <Panel title="Download from a direct link">
      <Field label="HTTPS URL of a .gguf file"><input value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} /></Field>
      <div className="grid3">
        <Field label="Expected SHA-256 (recommended)"><input value={f.sha256} onChange={(e) => setF({ ...f, sha256: e.target.value })} /></Field>
        <Field label="Display name"><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Licence"><input value={f.licence} onChange={(e) => setF({ ...f, licence: e.target.value })} /></Field>
      </div>
      <button className="btn primary" disabled={!f.url || busy} onClick={() => run(() => api.post("/api/models/download", { url: f.url, sha256: f.sha256 || null, name: f.name || null, licence: f.licence || null }), "Download started").then((r) => r && onStarted())}>Download</button>
    </Panel>
  );
}

function jobStages(j: any): { label: string; tone: string } {
  const d = j.result?.diagnostics || {};
  if (["queued", "running"].includes(j.status)) return { label: "downloading", tone: "info" };
  if (j.result?.paused || j.status === "cancelled") return { label: "paused — partial file kept", tone: "warn" };
  if (j.status === "completed") {
    const integrity = d.verification_result === "sha256_verified"
      ? "SHA-256 verified"
      : d.verification_result === "size_only"
        ? "size only — no source checksum"
        : "downloaded";
    const install = d.install_state === "installed" ? "installed" : d.install_state === "installed_unregistered"
      ? "file installed, registry pending recovery" : (d.install_state || "installed");
    return { label: `${integrity} · ${install}`, tone: d.verification_result === "sha256_verified" && d.install_state === "installed" ? "ok" : "warn" };
  }
  if (d.error_category === "checksum_mismatch" || /SHA-256 mismatch/i.test(j.error || "")) return { label: "checksum mismatch — quarantined, not installed", tone: "bad" };
  if (d.error_category) return { label: String(d.error_category).replace(/_/g, " "), tone: "bad" };
  return { label: j.status, tone: "bad" };
}

function Downloads() {
  const { data, error, reload } = useLoad(() => api.get("/api/jobs?limit=100"));
  const { busy, run } = useAction();
  const toast = useToast();
  const [diag, setDiag] = useState<{ id: string; text: string } | null>(null);
  const [diagLoading, setDiagLoading] = useState(false);
  const dl = (data || []).filter((j: any) => j.kind === "models.download" || j.kind === "models.repair_download");
  const openDiag = async (id: string) => {
    setDiagLoading(true);
    try {
      const r = await api.get(`/api/models/download/${id}/diagnostics`);
      setDiag({ id, text: r.text });
    } catch (e: any) {
      toast(String(e.message || e), true);
    } finally {
      setDiagLoading(false);
    }
  };
  return (
    <>
      <Panel tight title="Downloads" actions={<button className="btn small" onClick={reload}>Refresh</button>}>
        <div className="note small" style={{ marginBottom: 8 }}>
          Job status, integrity and installation are reported separately: a finished HTTP transfer is not the same as a
          verified file, and a verified file is not the same as a successful runtime load.
        </div>
        {!data ? <Loading error={error} /> : !dl.length ? <Empty title="No downloads yet" /> : (
          <table className="t">
            <thead><tr><th>File</th><th>Job</th><th>Integrity &amp; installation</th><th style={{ width: 220 }}>Progress</th><th>Message</th><th /></tr></thead>
            <tbody>
              {dl.map((j: any) => {
                const stage = jobStages(j);
                const d = j.result?.diagnostics || {};
                const canRepair = (d.error_category === "checksum_mismatch" || /SHA-256 mismatch/i.test(j.error || "")) && j.params.sha256 && j.params.size_bytes && !["queued", "running"].includes(j.status);
                return (
                  <tr key={j.id}>
                    <td className="small">{j.params.filename || j.params.url}</td>
                    <td><Badge v={j.result?.paused ? "paused" : j.status} /></td>
                    <td><Badge v={stage.label} tone={stage.tone} /></td>
                    <td><Progress value={j.progress} total={j.total} /><span className="small muted">{fmt.mb(j.progress)} / {fmt.mb(j.total)}</span></td>
                    <td className="small">{j.error ? j.error.split("\n")[0] : j.message}</td>
                    <td className="row">
                      {["queued", "running"].includes(j.status) && <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/jobs/${j.id}/cancel`), "Paused — partial file kept").then(reload)}>Pause</button>}
                      {(j.status === "failed" || j.status === "cancelled" || j.status === "interrupted" || j.result?.paused) && <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/models/download/${j.id}/resume`), "Resuming").then(reload)}>Resume</button>}
                      {canRepair && <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/models/download/${j.id}/repair`), "Repair started — only differing blocks are re-fetched").then(reload)}>Repair</button>}
                      <button className="btn small" disabled={diagLoading} onClick={() => openDiag(j.id)}>Details</button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Panel>
      {diag && (
        <Modal title={`Download diagnostics — ${diag.id}`} onClose={() => setDiag(null)} footer={
          <>
            <button className="btn" onClick={() => { navigator.clipboard?.writeText(diag.text).then(() => toast("Diagnostics copied"), () => toast("Could not access the clipboard", true)); }}>Copy report</button>
            <span className="spacer" />
            <button className="btn primary" onClick={() => setDiag(null)}>Close</button>
          </>
        }>
          <pre className="text">{diag.text}</pre>
        </Modal>
      )}
    </>
  );
}
