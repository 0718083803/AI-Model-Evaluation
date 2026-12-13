import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, qs } from "../api";
import { Badge, Empty, Field, Loading, Modal, PageHead, Panel, fmt, useAction, useLoad } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

const METHODS = ["auto", "exact_match", "normalized_match", "contains", "reference_tokens", "numeric", "json_schema", "classification", "judge", "human", "none"];
const SPLITS = ["test", "validation", "train", "all"];
const EVALUATOR_HINTS: Record<string, string> = {
  auto: "Uses the frozen version's evaluator.",
  exact_match: "Exact text after trimming outer whitespace; punctuation and wording matter.",
  normalized_match: "Ignores case, punctuation and whitespace, but still requires the same words; paraphrases score incorrect.",
  contains: "Reference must appear inside the response; lexical, not semantic.",
  reference_tokens: "Word-overlap F1; describes lexical similarity only.",
  judge: "Model-based estimate from the rubric; requires an independent configured judge.",
  human: "Waits for human marking; no automatic score.",
  none: "No automatic score.",
};

export default function Experiments() {
  const ws = useActiveWorkspaceId();
  const nav = useNavigate();
  const { data, error, reload } = useLoad(() => api.get(`/api/experiments${qs({ workspace_id: ws })}`), [ws]);
  const { data: datasets } = useLoad(() => api.get(`/api/datasets${qs({ workspace_id: ws })}`), [ws]);
  const { data: models } = useLoad(() => api.get("/api/models"));
  const { data: providers } = useLoad(() => api.get("/api/providers"));
  const { data: settings } = useLoad(() => api.get("/api/settings"));
  const { busy, run } = useAction();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    name: "", dataset_id: "", version_id: "", model_ids: [] as string[], split: "test", repeats: 1, blind: false,
    judge_provider_id: "", external_consent: false, method: "auto", max_score: 1, start: true,
  });

  const dsDetail = useLoad(
    () => (form.dataset_id ? api.get(`/api/datasets/${form.dataset_id}${qs({ workspace_id: ws })}`) : Promise.resolve(null)),
    [form.dataset_id, ws],
  );
  const frozen = useMemo(() => (dsDetail.data?.versions || []).filter((v: any) => v.status === "frozen"), [dsDetail.data]);
  const chosen = (dsDetail.data?.versions || []).find((v: any) => v.id === form.version_id);
  const selectedProvider = (providers || []).find((p: any) => p.id === form.judge_provider_id);
  const externalModels = (models || []).filter((m: any) => form.model_ids.includes(m.id) && m.is_external);
  const externalTargets = [
    ...externalModels.map((m: any) => `${m.name} (${m.provider_name || m.provider_base_url || "external provider"})`),
    ...(selectedProvider?.is_external ? [`judge ${selectedProvider.name} (${selectedProvider.base_url || "external service"})`] : []),
  ];
  const needsExternalConsent = externalTargets.length > 0 && !!settings?.external_ai_enabled;

  const create = () => {
    if (!form.version_id || !form.model_ids.length) return;
    run(
      () => api.post("/api/experiments", {
        workspace_id: ws, name: form.name.trim(), dataset_version_id: form.version_id, model_ids: form.model_ids,
        split: form.split, repeats: form.repeats, blind: form.blind, start: form.start,
        judge_provider_id: form.judge_provider_id || null, external_consent: form.external_consent,
        evaluation: form.method === "auto" ? null : { method: form.method, max_score: Number(form.max_score) || 1 },
      }),
      "Experiment created",
    ).then((r) => {
      if (r) {
        setOpen(false);
        reload();
        if (r.kind === "dataset") nav(`/experiments/${r.id}`);
      }
    });
  };

  return (
    <>
      <PageHead
        title="Dataset experiments"
        desc="Run one frozen dataset version against several models with identical instructions and generation settings. Every response keeps its prompt, timing, provider and evaluation evidence; completed results are immutable."
        children={<button className="btn primary" onClick={() => setOpen(true)}>New experiment</button>}
      />
      <Panel tight title={`Dataset experiments (${data?.length ?? 0})`}>
        {!data ? <Loading error={error} /> : !data.length ? <Empty title="No experiments in this workspace">Create one from a frozen dataset version.</Empty> : (
          <table className="t">
            <thead><tr><th>Name</th><th>Kind</th><th>Task</th><th>Status</th><th>Models</th><th>Split</th><th className="num">Repeats</th><th>Created</th><th /></tr></thead>
            <tbody>
              {data.map((e: any) => (
                <tr key={e.id}>
                  <td><Link to={e.kind === "dataset" ? `/experiments/${e.id}` : `/results/${e.id}`}><b>{e.name}</b></Link><div className="mono muted">{e.id}</div></td>
                  <td><Badge v={e.kind} tone={e.kind === "dataset" ? "info" : ""} /></td>
                  <td className="small">{e.task_type || "educational"}</td>
                  <td><Badge v={e.status} /></td>
                  <td className="small">{e.models.map((m: any) => m.name).join(", ")}</td>
                  <td>{e.split}</td><td className="num">{e.repeats}</td>
                  <td className="small">{fmt.date(e.created_at)}</td>
                  <td>
                    <div className="row">
                      <Link className="btn small" to={e.kind === "dataset" ? `/experiments/${e.id}` : `/results/${e.id}`}>Open</Link>
                      {["cancelled", "failed", "draft", "interrupted", "completed_with_failures"].includes(e.status) && (
                        <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/experiments/${e.id}/start`), "Experiment queued").then(reload)}>Resume</button>
                      )}
                      {e.kind === "dataset" && <button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/experiments/${e.id}/duplicate`, { name: `${e.name} (copy)` }), "Experiment duplicated").then(reload)}>Duplicate</button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
      <div className="note">Experiments created in the specialised education tools are listed here too (kind: benchmark). They keep their original workflow and appear in Results &amp; Leaderboards.</div>

      {open && (
        <Modal
          title="New dataset experiment"
          onClose={() => setOpen(false)}
          footer={<><button className="btn" onClick={() => setOpen(false)}>Cancel</button><button className="btn primary" disabled={busy || !form.name.trim() || !form.version_id || !form.model_ids.length || (needsExternalConsent && !form.external_consent)} onClick={create}>Create and start</button></>}
        >
          <Field label="Experiment name"><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <div className="grid2">
            <Field label="Dataset">
              <select value={form.dataset_id} onChange={(e) => setForm({ ...form, dataset_id: e.target.value, version_id: "" })}>
                <option value="">Choose a dataset…</option>
                {(datasets || []).map((d: any) => <option key={d.id} value={d.id}>{d.name} ({d.task_type})</option>)}
              </select>
            </Field>
            <Field label="Frozen version" hint={form.dataset_id && !frozen.length ? "Freeze a version in Datasets first." : undefined}>
              <select value={form.version_id} onChange={(e) => setForm({ ...form, version_id: e.target.value })}>
                <option value="">Choose a frozen version…</option>
                {frozen.map((v: any) => <option key={v.id} value={v.id}>v{v.version} — {v.record_count} records</option>)}
              </select>
            </Field>
          </div>
          {chosen && <div className="note">Splits: {JSON.stringify(chosen.stats?.splits || {})}. Only records in the chosen split are sent to the models.</div>}
          <Field label="Models" hint="All selected models receive the same prompts and generation settings.">
            <div className="scroll" style={{ maxHeight: 170, border: "1px solid var(--line)", borderRadius: 4, padding: 8 }}>
              {(models || []).map((m: any) => (
                <label className="check" key={m.id}>
                  <input
                    type="checkbox"
                    checked={form.model_ids.includes(m.id)}
                    onChange={(e) => setForm({ ...form, model_ids: e.target.checked ? [...form.model_ids, m.id] : form.model_ids.filter((x) => x !== m.id) })}
                  />
                  <span>{m.name} <span className="small muted">{m.runtime} · {m.installation_state || "remote"}{m.loaded ? " · loaded" : ""}</span></span>
                </label>
              ))}
              {!models?.length && <div className="muted small">No models registered. Add one in Model Laboratory.</div>}
            </div>
          </Field>
          <div className="grid3">
            <Field label="Split"><select value={form.split} onChange={(e) => setForm({ ...form, split: e.target.value })}>{SPLITS.map((s) => <option key={s}>{s}</option>)}</select></Field>
            <Field label="Repeats per record" hint="Seeds vary only if configured."><input type="number" min={1} max={20} value={form.repeats} onChange={(e) => setForm({ ...form, repeats: Number(e.target.value) })} /></Field>
            <div style={{ paddingTop: 22 }}><label className="check"><input type="checkbox" checked={form.blind} onChange={(e) => setForm({ ...form, blind: e.target.checked })} /><span>Blind mode</span></label></div>
          </div>
          <div className="grid2">
            <Field label="Judge provider (model-based evaluators only)">
              <select value={form.judge_provider_id} onChange={(e) => setForm({ ...form, judge_provider_id: e.target.value })}>
                <option value="">No judge (judge methods await human review)</option>
                {(providers || []).map((p: any) => <option key={p.id} value={p.id}>{p.name} — {p.kind}{p.is_external ? " · external" : " · local"}</option>)}
              </select>
            </Field>
            <Field label="Evaluator override" hint="The dataset version's evaluation is used unless you override it here.">
              <select value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })}>{METHODS.map((m) => <option key={m}>{m}</option>)}</select>
            </Field>
          </div>
          {EVALUATOR_HINTS[form.method] && <div className="note small">{EVALUATOR_HINTS[form.method]}</div>}
          {form.method !== "auto" && <Field label="Maximum score"><input type="number" min={0.01} value={form.max_score} onChange={(e) => setForm({ ...form, max_score: Number(e.target.value) })} /></Field>}
          {externalTargets.length > 0 && (
            <div className="check">
              {needsExternalConsent ? (
                <>
                  <input type="checkbox" checked={form.external_consent} onChange={(e) => setForm({ ...form, external_consent: e.target.checked })} />
                  <span className="err">This run would send the selected dataset questions, prompts and reference answers to an external provider: {externalTargets.join("; ")}. I confirm this per-run transmission. It is recorded only for this experiment.</span>
                </>
              ) : (
                <span className="note warn small" style={{ margin: 0 }}>External AI is disabled in Settings, so nothing will be sent to {externalTargets.join("; ")}. External models will fail to run and external judges leave answers pending until you enable external AI in Settings and create a run with per-run consent.</span>
              )}
            </div>
          )}
          <div className="check"><input type="checkbox" checked={form.start} onChange={(e) => setForm({ ...form, start: e.target.checked })} /><span>Start immediately after creation</span></div>
          <div className="note warn">Dry-run (mock) models are labelled as such everywhere and never counted as real model performance. GPU/VRAM metrics are unavailable unless the runtime reports them.</div>
        </Modal>
      )}
    </>
  );
}
