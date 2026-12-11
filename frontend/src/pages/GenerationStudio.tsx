// Dataset Studio panels for generation with free local models (llama.cpp / Ollama).
// Everything here calls /api/generation. Nothing is sent to a cloud service.
import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, Empty, Field, Loading, Panel, Progress, fmt, useAction, useLoad } from "../components/ui";

const QTYPES = ["short_answer", "explanation", "multiple_choice", "application", "definition", "calculation", "structured", "problem_solving", "interpretation"];

function parseDist(s: string): Record<string, number> {
  const out: Record<string, number> = {};
  for (const part of s.split(",")) {
    const m = part.trim().match(/^([a-z_]+)\s+([\d.]+)%?$/i);
    if (m) out[m[1].toLowerCase()] = Number(m[2]) / 100;
  }
  return out;
}

/** Model picker with the conservative resource assessment shown next to it. */
export function ModelPicker({ value, onChange, nCtx }: { value: string; onChange: (id: string) => void; nCtx: number }) {
  const { data, error, reload } = useLoad(() => api.get(`/api/generation/models?n_ctx=${nCtx}`), [nCtx]);
  const models = data?.models || [];
  const m = models.find((x: any) => x.id === value);
  const r = m?.resources;
  return (
    <>
      <Field label="Local model" hint="Only installed local models are listed. No paid or cloud APIs are used.">
        <div className="row inline">
          <select value={value} onChange={(e) => onChange(e.target.value)}>
            <option value="">Select…</option>
            {models.map((x: any) => (
              <option key={x.id} value={x.id}>
                {x.name}{x.quantization ? ` · ${x.quantization}` : ""}{x.size_bytes ? ` · ${fmt.mb(x.size_bytes)}` : ""}{x.is_dry_run ? " · dry run (mock)" : ""}
              </option>
            ))}
          </select>
          <button className="btn small" onClick={reload}>Re-check resources</button>
        </div>
      </Field>
      {!data && <Loading error={error} />}
      {m && (
        <div className={`note small ${r?.allowed === false ? "bad" : ""}`}>
          <div>Licence: {m.licence || "unknown"} · context {m.context_length ?? "?"} · status <Badge v={m.verification_status} /></div>
          {r?.estimated_ram_mb != null && (
            <div>Estimated RAM {r.estimated_ram_mb} MB + safety margin {r.safety_margin_mb} MB · available {r.ram_available_mb} MB{r.ram_reclaimable_mb ? ` (+${r.ram_reclaimable_mb} MB from our own loaded model)` : ""}</div>
          )}
          {r?.allowed === false && <div><b>Will not start:</b> {r.reasons.join(" ")}</div>}
          {r?.warnings?.length > 0 && <div>{r.warnings.join(" ")}</div>}
          {m.is_dry_run && <div><b>Dry run:</b> the mock provider returns canned output. Results are not model performance.</div>}
        </div>
      )}
      {data?.loaded?.model_id && <div className="small muted">Loaded now: {data.loaded.model_id} (pid {data.loaded.pid ?? "?"}, {data.loaded.rss_mb ?? "?"} MB)</div>}
    </>
  );
}

function SettingsForm({ s, setS, kind }: { s: any; setS: (s: any) => void; kind: "textbook" | "answers" }) {
  const num = (k: string) => (e: any) => setS({ ...s, [k]: e.target.value === "" ? null : Number(e.target.value) });
  return (
    <details style={{ marginBottom: 10 }}>
      <summary className="small">Generation settings (stored with every generated record)</summary>
      <div className="grid3" style={{ marginTop: 8 }}>
        <Field label="Temperature"><input type="number" step="0.05" value={s.temperature} onChange={num("temperature")} /></Field>
        <Field label="Top-p"><input type="number" step="0.05" value={s.top_p} onChange={num("top_p")} /></Field>
        <Field label="Top-k"><input type="number" value={s.top_k ?? ""} onChange={num("top_k")} /></Field>
        <Field label="Repeat penalty"><input type="number" step="0.05" value={s.repeat_penalty} onChange={num("repeat_penalty")} /></Field>
        <Field label="Seed" hint="recorded; ignored if unsupported"><input type="number" value={s.seed ?? ""} onChange={num("seed")} /></Field>
        <Field label="Max output tokens"><input type="number" value={s.max_tokens} onChange={num("max_tokens")} /></Field>
        <Field label="Context size" hint="capped at the model's limit"><input type="number" value={s.n_ctx} onChange={num("n_ctx")} /></Field>
        <Field label="Items per run" hint="batch pauses after this many"><input type="number" value={s.batch_size} onChange={num("batch_size")} /></Field>
        <Field label="Timeout per request (s)"><input type="number" value={s.timeout_s} onChange={num("timeout_s")} /></Field>
        {kind === "textbook" && <Field label="Passage size (characters)"><input type="number" value={s.passage_chars} onChange={num("passage_chars")} /></Field>}
        {kind === "textbook" && <Field label="Questions per passage"><input type="number" value={s.questions_per_passage} onChange={num("questions_per_passage")} /></Field>}
      </div>
      <label className="check"><input type="checkbox" checked={s.release_model_after_batch} onChange={(e) => setS({ ...s, release_model_after_batch: e.target.checked })} /> Unload the model when the run ends (frees memory)</label>
    </details>
  );
}

function useDefaults() {
  const [s, setS] = useState<any>(null);
  const { data } = useLoad(() => api.get("/api/generation/defaults"));
  useEffect(() => { if (data && !s) setS(data.settings); }, [data, s]);
  return [s, setS] as const;
}

function PermissionNote({ p }: { p: any }) {
  if (!p) return null;
  return <div className={`note small ${p.allowed ? "" : "bad"}`}>Permission: <b>{p.permission_status || p.status || "UNKNOWN"}</b> — {p.allowed ? "permitted for this use." : p.reason || "not permitted for this use."} The status is never changed by processing; record permissions in the Document Library.</div>;
}

export function TextbookBatchPanel({ onBatch }: { onBatch: (id: string) => void }) {
  const { data: sources, error } = useLoad(() => api.get("/api/generation/sources?workflow=textbook"));
  const [s, setS] = useDefaults();
  const [f, setF] = useState<any>({ document_id: "", page_from: "", page_to: "", chapter: "", topic_keyword: "", subject: "", form: "", topic: "", language: "English" });
  const [types, setTypes] = useState("short_answer 30%, explanation 20%, multiple_choice 20%, application 20%, definition 10%");
  const [diff, setDiff] = useState("easy 40%, medium 40%, hard 20%");
  const [preview, setPreview] = useState<any>(null);
  const { busy, run } = useAction();
  const src = sources?.find((d: any) => d.id === f.document_id);
  const body = () => ({
    ...f, page_from: f.page_from ? Number(f.page_from) : null, page_to: f.page_to ? Number(f.page_to) : null,
    subject: f.subject || null, form: f.form || null, topic: f.topic || null, chapter: f.chapter || null, topic_keyword: f.topic_keyword || null,
    settings: { ...s, difficulty_distribution: parseDist(diff), question_type_distribution: parseDist(types) },
  });
  if (!s) return <Loading />;
  return (
    <Panel title="Generate original questions from a textbook (local model)">
      <div className="note small">Each passage is sent to the local model on its own, with its page/paragraph reference. Output is labelled <b>SYNTHETIC_BENCHMARK_QUESTION</b>: original questions written from the textbook, not official ZIMSEC questions. Learning objectives are left blank unless a human links a real syllabus objective. Questions that copy the textbook are rejected automatically.</div>
      {!sources ? <Loading error={error} /> : !sources.length ? <Empty title="No textbook sources">Import textbooks or notes in the Document Library.</Empty> : (
        <div className="grid2">
          <div>
            <Field label="Source document">
              <select value={f.document_id} onChange={(e) => (setF({ ...f, document_id: e.target.value }), setPreview(null))}>
                <option value="">Select…</option>
                {sources.map((d: any) => <option key={d.id} value={d.id}>{d.eligible ? "" : "⛔ "}{d.filename} — {d.subject || "?"} · {d.permission_status} · {d.page_count} p</option>)}
              </select>
            </Field>
            {src && <PermissionNote p={{ ...src.permission, permission_status: src.permission_status }} />}
            <div className="grid2">
              <Field label="From page"><input type="number" value={f.page_from} onChange={(e) => setF({ ...f, page_from: e.target.value })} /></Field>
              <Field label="To page"><input type="number" value={f.page_to} onChange={(e) => setF({ ...f, page_to: e.target.value })} /></Field>
              <Field label="Chapter contains"><input value={f.chapter} onChange={(e) => setF({ ...f, chapter: e.target.value })} /></Field>
              <Field label="Passage keyword"><input value={f.topic_keyword} onChange={(e) => setF({ ...f, topic_keyword: e.target.value })} /></Field>
              <Field label="Subject (blank = classification)"><input value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} /></Field>
              <Field label="Form"><input value={f.form} onChange={(e) => setF({ ...f, form: e.target.value })} /></Field>
              <Field label="Topic"><input value={f.topic} onChange={(e) => setF({ ...f, topic: e.target.value })} /></Field>
              <Field label="Language"><input value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })} /></Field>
            </div>
          </div>
          <div>
            <ModelPicker value={s.model_id || ""} onChange={(id) => setS({ ...s, model_id: id || null })} nCtx={s.n_ctx} />
            <Field label="Difficulty distribution"><input value={diff} onChange={(e) => setDiff(e.target.value)} /></Field>
            <Field label="Question type distribution" hint={`types: ${QTYPES.join(", ")}`}><input value={types} onChange={(e) => setTypes(e.target.value)} /></Field>
            <SettingsForm s={s} setS={setS} kind="textbook" />
          </div>
        </div>
      )}
      <div className="row">
        <button className="btn" disabled={!f.document_id || busy} onClick={() => run(async () => setPreview(await api.post("/api/generation/textbook/preview", body())))}>Preview extraction</button>
        <button className="btn primary" disabled={!f.document_id || !s.model_id || busy || (src && !src.eligible)} onClick={() => run(async () => {
          const r = await api.post("/api/generation/textbook", body());
          onBatch(r.batch_id);
        }, "Batch created and queued")}>Create batch and start</button>
      </div>
      {preview && (
        <div style={{ marginTop: 10 }}>
          <PermissionNote p={preview.permission} />
          <div className="small">{preview.passage_count} passage(s) · ~{preview.estimated_questions} question(s) · text: {preview.document.text_kind} · chapters found: {preview.chapters.length ? preview.chapters.slice(0, 8).join("; ") : "none"}</div>
          <div className="scroll" style={{ maxHeight: 340 }}>
            <table className="t">
              <thead><tr><th>#</th><th>Reference</th><th>Chapter</th><th className="num">Chars</th><th>Quality</th><th>Preview</th></tr></thead>
              <tbody>{preview.passages.map((p: any) => (
                <tr key={p.idx}><td>{p.idx + 1}</td><td className="small">{p.passage_ref}</td><td className="small">{p.chapter || "—"}</td><td className="num">{p.chars}</td>
                  <td className="small">{p.quality ? <Badge v={p.quality} tone={p.quality === "ok" ? "ok" : "warn"} /> : null}</td>
                  <td className="small" style={{ maxWidth: 420 }}>{p.preview.slice(0, 200)}…</td></tr>
              ))}</tbody>
            </table>
          </div>
        </div>
      )}
    </Panel>
  );
}

export function ExamAnswerPanel({ onBatch }: { onBatch: (id: string) => void }) {
  const { data: sources, error } = useLoad(() => api.get("/api/generation/sources?workflow=exam"));
  const [s, setS] = useDefaults();
  const [doc, setDoc] = useState("");
  const [result, setResult] = useState<any>(null);
  const { busy, run } = useAction();
  const src = sources?.find((d: any) => d.id === doc);
  if (!s) return <Loading />;
  return (
    <Panel title="Propose worked answers and marking guides for extracted exam questions (local model)">
      <div className="note small">Proposed answers are drafts, never official marking schemes. Printed marks are used as-is; when marks are not printed the rubric marks stay 0 and the question is flagged. Questions that need a missing diagram are flagged <b>NEEDS_SOURCE_VISUAL_REVIEW</b> and skipped until a reviewer confirms the visual is transcribed; incomplete questions are skipped; low-confidence answers are flagged <b>ANSWER_UNCERTAIN</b>. To answer selected questions only, use the Questions tab.</div>
      {!sources ? <Loading error={error} /> : !sources.length ? <Empty title="No exam papers">Import and extract exam papers first.</Empty> : (
        <div className="grid2">
          <div>
            <Field label="Examination paper">
              <select value={doc} onChange={(e) => setDoc(e.target.value)}>
                <option value="">Select…</option>
                {sources.map((d: any) => <option key={d.id} value={d.id}>{d.eligible ? "" : "⛔ "}{d.filename} — {d.subject || "?"} {d.exam_year || ""} · {d.permission_status} · {d.questions} q</option>)}
              </select>
            </Field>
            {src && <PermissionNote p={{ ...src.permission, permission_status: src.permission_status }} />}
          </div>
          <div>
            <ModelPicker value={s.model_id || ""} onChange={(id) => setS({ ...s, model_id: id || null })} nCtx={s.n_ctx} />
            <SettingsForm s={s} setS={setS} kind="answers" />
          </div>
        </div>
      )}
      <button className="btn primary" disabled={!doc || !s.model_id || busy || (src && !src.eligible)} onClick={() => run(async () => {
        const r = await api.post("/api/generation/exam-answers", { document_id: doc, settings: s });
        setResult(r);
        onBatch(r.batch_id);
      })}>Create batch and start</button>
      {result && <div className="note small" style={{ marginTop: 8 }}>{result.questions} question(s) in batch; {result.blocked.length} blocked before generation{result.blocked.length ? `: ${result.blocked.slice(0, 5).map((b: any) => b.reason).join(" · ")}` : ""}.</div>}
    </Panel>
  );
}

export function BatchesPanel({ focus }: { focus: string | null }) {
  const { data, error, reload } = useLoad(() => api.get("/api/generation/batches"));
  const [open, setOpen] = useState<string | null>(focus);
  useEffect(() => { if (focus) setOpen(focus); }, [focus]);
  const active = (data || []).some((b: any) => ["queued", "running"].includes(b.job?.status));
  useEffect(() => {
    if (!active) return;
    const t = setInterval(reload, 2500);
    return () => clearInterval(t);
  }, [active, reload]);
  return (
    <>
      <Panel tight title="Generation batches" actions={<button className="btn small" onClick={reload}>Refresh</button>}>
        {!data ? <Loading error={error} /> : !data.length ? <Empty title="No batches yet">Create one from the textbook or exam-answer tabs.</Empty> : (
          <table className="t">
            <thead><tr><th>Created</th><th>Kind</th><th>Model</th><th>Status</th><th>Progress</th><th className="num">Questions</th></tr></thead>
            <tbody>{data.map((b: any) => (
              <tr key={b.id} className="click" onClick={() => setOpen(b.id)}>
                <td className="small">{fmt.date(b.created_at)}</td><td>{b.kind}</td>
                <td className="small">{b.model?.label}{b.model?.is_dry_run ? " (dry run)" : ""}</td>
                <td><Badge v={b.status} /></td>
                <td className="small">{b.counts.done || 0} done · {b.counts.failed || 0} failed · {b.counts.pending || 0} pending{b.counts.blocked ? ` · ${b.counts.blocked} blocked` : ""}
                  {b.job && ["queued", "running"].includes(b.job.status) && <Progress value={b.job.progress} total={b.job.total} />}</td>
                <td className="num">{b.counts.questions_created}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </Panel>
      {open && <BatchDetail id={open} onChange={reload} />}
    </>
  );
}

function BatchDetail({ id, onChange }: { id: string; onChange: () => void }) {
  const { data: b, error, reload } = useLoad(() => api.get(`/api/generation/batches/${id}`), [id]);
  const { busy, run } = useAction();
  const running = b?.job && ["queued", "running"].includes(b.job.status);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(reload, 2500);
    return () => clearInterval(t);
  }, [running, reload]);
  const act = (a: string) => run(() => api.post(`/api/generation/batches/${id}/${a}`, {}), `Batch: ${a}`).then(() => (reload(), onChange()));
  if (!b) return <Panel title="Batch"><Loading error={error} /></Panel>;
  return (
    <Panel title={<>Batch {b.kind} <Badge v={b.status} /></>} actions={
      <div className="row inline">
        <button className="btn small" disabled={busy || running || ["completed", "cancelled"].includes(b.status)} onClick={() => act("resume")}>Resume</button>
        <button className="btn small" disabled={busy || running || !b.counts.failed} onClick={() => act("retry-failed")}>Retry failed only</button>
        <button className="btn small" disabled={busy || !running} onClick={() => act("pause")}>Pause</button>
        <button className="btn small danger" disabled={busy || b.status === "cancelled"} onClick={() => act("cancel")}>Cancel</button>
      </div>
    }>
      <div className="small">Model: {b.model?.label} {b.model?.sha256 ? `· sha256 ${String(b.model.sha256).slice(0, 12)}…` : ""} · prompt {b.prompt_version} · {b.counts.questions_created} question(s) created</div>
      {b.job?.message && <div className="small muted">{b.job.message}</div>}
      {b.error && <div className="note bad small">{b.error}</div>}
      <details><summary className="small">Settings used</summary><pre className="text small">{JSON.stringify(b.config, null, 2)}</pre></details>
      <div className="scroll" style={{ maxHeight: 420 }}>
        <table className="t">
          <thead><tr><th>#</th><th>Source</th><th>Status</th><th className="num">Tries</th><th>Metrics</th><th>Problems</th></tr></thead>
          <tbody>{b.chunks.map((c: any) => (
            <tr key={c.id}>
              <td>{c.idx + 1}</td>
              <td className="small" style={{ maxWidth: 260 }}>{c.passage_ref || c.question_id}{c.chapter ? ` · ${c.chapter}` : ""}</td>
              <td><Badge v={c.status} tone={c.status === "done" ? "ok" : c.status === "failed" || c.status === "blocked" ? "bad" : undefined} /></td>
              <td className="num">{c.attempts}</td>
              <td className="small">{c.metrics?.latency_ms != null ? `${(c.metrics.latency_ms / 1000).toFixed(1)}s` : ""}{c.metrics?.tokens_per_s ? ` · ${Number(c.metrics.tokens_per_s).toFixed(1)} tok/s` : ""}{c.metrics?.json_valid === false ? " · invalid JSON" : ""}</td>
              <td className="small" style={{ maxWidth: 380 }}>{c.error}{(c.structural_issues || []).slice(0, 3).map((i: any, k: number) => <div key={k}>{typeof i === "string" ? i : i.message || JSON.stringify(i)}</div>)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </Panel>
  );
}

export function ComparisonPanel() {
  const { data, error } = useLoad(() => api.get("/api/generation/comparison"));
  return (
    <Panel tight title="Dataset-generation model comparison">
      {!data ? <Loading error={error} /> : (
        <>
          <div className="note small" style={{ margin: 10 }}>{data.note}</div>
          {!data.rows.length ? <Empty title="No generation runs yet" /> : (
            <div className="scroll"><table className="t">
              <thead><tr><th>Model</th><th>Workflow</th><th className="num">Items</th><th className="num">JSON valid</th><th className="num">Completed</th><th className="num">Structurally valid</th><th className="num">Approved by humans</th><th className="num">Verifier agreement</th><th className="num">Mean latency</th><th className="num">tok/s</th><th className="num">Peak RAM</th></tr></thead>
              <tbody>{data.rows.map((r: any, i: number) => (
                <tr key={i}>
                  <td>{r.model}{r.is_dry_run ? <> <Badge v="dry run" tone="warn" /></> : null}</td><td>{r.task}</td>
                  <td className="num">{r.attempted}</td>
                  <td className="num">{r.json_validity_rate != null ? `${Math.round(r.json_validity_rate * 100)}%` : "—"}</td>
                  <td className="num">{r.task_completion_rate != null ? `${Math.round(r.task_completion_rate * 100)}%` : "—"}</td><td className="num">{r.structural_validity_rate != null ? `${Math.round(r.structural_validity_rate * 100)}%` : "—"}</td>
                  <td className="num">{r.human_approved} / {r.human_reviewed}</td>
                  <td className="num">{r.verifier_agreement_rate != null ? `${Math.round(r.verifier_agreement_rate * 100)}%` : "—"}</td>
                  <td className="num">{r.mean_latency_ms != null ? `${(r.mean_latency_ms / 1000).toFixed(1)}s` : "—"}</td><td className="num">{r.mean_tokens_per_s ?? "—"}</td><td className="num">{r.peak_rss_mb ? `${r.peak_rss_mb} MB` : "—"}</td>
                </tr>
              ))}</tbody>
            </table></div>
          )}
        </>
      )}
    </Panel>
  );
}

