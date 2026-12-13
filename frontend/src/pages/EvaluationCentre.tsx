import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, qs } from "../api";
import { Badge, Empty, Field, Loading, PageHead, Panel, Progress, fmt, useAction, useLoad } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";
import { GenerationForm } from "./ModelLab";

export default function EvaluationCentre() {
  const ws = useActiveWorkspaceId();
  const { data: models } = useLoad(() => api.get("/api/models"));
  const { data: suites } = useLoad(() => api.get(`/api/benchmarks${qs({ workspace_id: ws })}`), [ws]);
  const { data: templates } = useLoad(() => api.get("/api/prompt-templates"));
  const { data: scoring } = useLoad(() => api.get("/api/scoring-profiles"));
  const { data: providers } = useLoad(() => api.get("/api/providers"));
  const { data: settings } = useLoad(() => api.get("/api/settings"));
  const { data: profiles } = useLoad(() => api.get("/api/models/profiles/list"));
  const [f, setF] = useState<any>({ name: `Small model comparison — ${new Date().toLocaleDateString()}`, model_ids: [], benchmark_version_ids: [], benchmark_weights: {}, split: "test", prompt_template_id: "", scoring_profile_id: "", judge_provider_id: undefined, second_judge_provider_id: undefined, repeats: 1, vary_seed_per_repeat: false, retrieval_k: 3, timeout_s: 300, external_consent: false });
  const [gen, setGen] = useState<any>(null);
  const { busy, run } = useAction();

  if (!models || !suites || !templates || !settings) return <Loading />;
  const published = suites.flatMap((s: any) => s.versions.filter((v: any) => v.status === "published").map((v: any) => ({ ...v, suite: s.name, split_counts: v.split_counts ?? v.summary?.splits ?? {} })));
  const g = gen ?? settings.generation_defaults;
  const judgeId = f.judge_provider_id === undefined ? settings.judge_provider_id : f.judge_provider_id;
  const judge = providers?.find((p: any) => p.id === judgeId);
  const secondJudge = providers?.find((p: any) => p.id === (f.second_judge_provider_id ?? settings.second_judge_provider_id));
  const externalModels = models.filter((m: any) => f.model_ids.includes(m.id) && m.is_external);
  const externalTargets = [
    ...externalModels.map((m: any) => `${m.name} (${m.provider_name || m.provider_base_url || "external provider"})`),
    ...(judge?.is_external ? [`judge ${judge.name} (${judge.base_url || "external service"})`] : []),
    ...(secondJudge?.is_external ? [`second judge ${secondJudge.name} (${secondJudge.base_url || "external service"})`] : []),
  ];
  const needsExternalConsent = externalTargets.length > 0 && !!settings.external_ai_enabled;
  const tpl = templates.find((t: any) => t.id === f.prompt_template_id);
  const toggle = (k: string, id: string) => setF({ ...f, [k]: f[k].includes(id) ? f[k].filter((x: string) => x !== id) : [...f[k], id] });
  const selectedVersions = published.filter((v: any) => f.benchmark_version_ids.includes(v.id));
  const questionsInSplit = selectedVersions.reduce((n: number, v: any) => n + (f.split === "all" ? v.n_items : (v.split_counts?.[f.split] ?? 0)), 0);
  const dryRunSelected = models.filter((m: any) => f.model_ids.includes(m.id) && m.runtime === "mock");

  return (
    <>
      <PageHead title="Benchmark evaluation" desc="Run selected benchmarks against one or more models under identical prompts, generation settings and marking rules. Completed responses are saved as they are produced; cancelled or interrupted experiments resume where they stopped." />
      <RunningExperiments />
      <div className="split">
        <div>
          <Panel title="1 · Models">
            {!models.length ? <Empty title="No models"><Link to="/models">Register a model</Link></Empty> : models.filter((m: any) => m.verification_status !== "retired" && m.verification_status !== "unsupported_format").map((m: any) => (
              <label key={m.id} className="check">
                <input type="checkbox" checked={f.model_ids.includes(m.id)} onChange={() => toggle("model_ids", m.id)} />
                <span>{m.name} <span className="muted small">{m.runtime === "mock" ? "dry-run" : m.runtime} · {m.quantization || ""} · {fmt.params(m.parameter_count)}</span> <Badge v={m.verification_status} /></span>
              </label>
            ))}
          </Panel>
          <Panel title="2 · Benchmarks">
            {!published.length ? <Empty title="No published benchmarks"><Link to="/benchmarks">Publish a benchmark version</Link></Empty> : published.map((v: any) => (
              <div key={v.id} className="row" style={{ marginBottom: 6 }}>
                <label className="check" style={{ margin: 0, flex: 1 }}>
                  <input type="checkbox" checked={f.benchmark_version_ids.includes(v.id)} onChange={() => toggle("benchmark_version_ids", v.id)} />
                  <span>{v.suite} v{v.version} <span className="muted small">{v.n_items} questions · {v.purpose}</span></span>
                </label>
                {f.benchmark_version_ids.includes(v.id) && <label className="small inline">weight <input type="number" step="0.1" style={{ width: 64 }} value={f.benchmark_weights[v.id] ?? 1} onChange={(e) => setF({ ...f, benchmark_weights: { ...f.benchmark_weights, [v.id]: Number(e.target.value) } })} /></label>}
              </div>
            ))}
            <div className="small muted">Each benchmark is always reported separately; the weights only define the combined overall figure.</div>
            {selectedVersions.length > 0 && (questionsInSplit > 0
              ? <div className="small muted" style={{ marginTop: 6 }}>{questionsInSplit} question(s) will run in the selected split.</div>
              : <div className="note warn small" style={{ marginTop: 6 }}>None of the selected benchmarks has questions in the “{f.split}” split. Choose {Object.entries(selectedVersions[0].split_counts || {}).filter(([, n]: any) => n > 0).map(([k]) => k).join(" / ") || "another split"} or another benchmark.</div>)}
          </Panel>
          {selectedVersions[0] && <BenchmarkPreview vid={selectedVersions[0].id} name={selectedVersions[0].suite} split={f.split} />}
          <Panel title="3 · Prompting & mode">
            <div className="grid2">
              <Field label="Experiment name"><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
              <Field label="Dataset split" hint="Use dev/validation while tuning prompts; reserve the hidden test split for formal comparison.">
                <select value={f.split} onChange={(e) => setF({ ...f, split: e.target.value })}><option value="test">Hidden test</option><option value="validation">Validation</option><option value="dev">Development</option><option value="all">All splits</option></select>
              </Field>
            </div>
            <Field label="Prompt template" hint={tpl ? (tpl.mode === "education_integrated" ? "Education-integrated: the model also receives retrieved notes from approved textbooks/notes (exam papers and marking schemes are excluded) and the study tutor instructions." : "Model-only: question + standard instructions.") : undefined}>
              <select value={f.prompt_template_id} onChange={(e) => setF({ ...f, prompt_template_id: e.target.value })}>
                <option value="">Select…</option>
                {templates.map((t: any) => <option key={t.id} value={t.id}>{t.name} v{t.version} ({t.mode})</option>)}
              </select>
            </Field>
            {tpl && <pre className="text small" style={{ maxHeight: 160 }}>{tpl.system_prompt}{"\n\n"}{tpl.user_template}</pre>}
          </Panel>
        </div>
        <div>
          <Panel title="4 · Marking">
            <Field label="Evaluation judge (subjective answers)" hint="Multiple choice and numeric answers are always marked deterministically. Without a judge, subjective answers wait for human marking (never scored by guess).">
              <select value={judgeId ?? ""} onChange={(e) => setF({ ...f, judge_provider_id: e.target.value || null })}>
                <option value="">None — human marking</option>
                {providers?.map((p: any) => <option key={p.id} value={p.id}>{p.name} ({p.model_name || p.kind}) {p.is_external ? "· external" : "· local"}</option>)}
              </select>
            </Field>
            {judge?.is_external && <div className="note warn small">External judge: for each subjective answer the question, approved reference answer, rubric and the anonymised model response are sent to {judge.base_url}. Questions whose source document is not marked “external processing permitted”, or if external AI is disabled in Settings, stay pending for human marking.</div>}
            <Field label="Second independent judge (optional)" hint="Large disagreements are flagged for human adjudication.">
              <select value={f.second_judge_provider_id ?? settings.second_judge_provider_id ?? ""} onChange={(e) => setF({ ...f, second_judge_provider_id: e.target.value || null })}>
                <option value="">None</option>
                {providers?.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </Field>
            <Field label="Scoring profile (academic weights)">
              <select value={f.scoring_profile_id} onChange={(e) => setF({ ...f, scoring_profile_id: e.target.value })}>
                <option value="">Default</option>
                {scoring?.profiles.map((p: any) => <option key={p.id} value={p.id}>{p.name} v{p.version} — {Object.entries(p.weights).map(([k, w]: any) => `${k} ${Math.round(w * 100)}%`).join(", ")}</option>)}
              </select>
            </Field>
          </Panel>
          <Panel title="5 · Runtime & generation">
            {profiles?.length > 0 && (
              <Field label="Load saved profile">
                <select onChange={(e) => { const p = profiles.find((x: any) => x.id === e.target.value); if (p) setGen(p.params); }}>
                  <option value="">—</option>{profiles.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </Field>
            )}
            <GenerationForm value={g} onChange={setGen} />
            <div className="grid3">
              <Field label="Repeated runs" hint="> 1 measures consistency"><input type="number" min={1} max={20} value={f.repeats} onChange={(e) => setF({ ...f, repeats: Number(e.target.value) })} /></Field>
              <Field label="Timeout per answer (s)"><input type="number" value={f.timeout_s} onChange={(e) => setF({ ...f, timeout_s: Number(e.target.value) })} /></Field>
              <Field label="Retrieved passages (education mode)"><input type="number" value={f.retrieval_k} onChange={(e) => setF({ ...f, retrieval_k: Number(e.target.value) })} /></Field>
            </div>
            <label className="check"><input type="checkbox" checked={f.vary_seed_per_repeat} onChange={(e) => setF({ ...f, vary_seed_per_repeat: e.target.checked })} /> Vary seed per repeat (otherwise identical seeds test determinism)</label>
          </Panel>
          {dryRunSelected.length > 0 && <div className="note warn small" style={{ marginBottom: 8 }}>A dry-run placeholder model is selected. Its answers are generated locally, are not real model inference and must not be used for acceptance evidence.</div>}
          {externalTargets.length > 0 && (needsExternalConsent ? (
            <label className="check" style={{ marginBottom: 8 }}>
              <input type="checkbox" checked={f.external_consent} onChange={(e) => setF({ ...f, external_consent: e.target.checked })} />
              <span className="err">This run would send the benchmark questions, retrieved passages and generated answers to an external provider: {externalTargets.join("; ")}. I confirm this per-run transmission. It is recorded only for this experiment.</span>
            </label>
          ) : (
            <div className="note warn small" style={{ marginBottom: 8 }}>External AI is disabled in Settings, so nothing will be sent to {externalTargets.join("; ")}. External models will fail to run and external judges leave answers pending until you enable external AI in Settings and run with per-run consent.</div>
          ))}
          <button className="btn primary" style={{ height: 36, width: "100%", justifyContent: "center" }}
            disabled={busy || !f.model_ids.length || !f.benchmark_version_ids.length || !f.prompt_template_id || questionsInSplit === 0 || (needsExternalConsent && !f.external_consent)}
            onClick={() => run(() => api.post("/api/experiments", { ...f, workspace_id: ws, external_consent: f.external_consent, generation: g, scoring_profile_id: f.scoring_profile_id || null, judge_provider_id: judgeId ?? null, second_judge_provider_id: f.second_judge_provider_id ?? settings.second_judge_provider_id ?? null }), "Experiment queued")}>
            Run experiment ({f.model_ids.length} model{f.model_ids.length === 1 ? "" : "s"} × {f.benchmark_version_ids.length} benchmark{f.benchmark_version_ids.length === 1 ? "" : "s"} × {f.repeats} run{f.repeats === 1 ? "" : "s"})
          </button>
        </div>
      </div>
    </>
  );
}

function BenchmarkPreview({ vid, name, split }: { vid: string; name: string; split: string }) {
  const ws = useActiveWorkspaceId();
  const { data, error } = useLoad(() => api.get(`/api/benchmarks/versions/${vid}${qs({ workspace_id: ws })}`), [vid, ws]);
  if (!data) return <Panel title="Questions"><Loading error={error} /></Panel>;
  const items = (data.items || []).filter((i: any) => split === "all" || i.split === split);
  return (
    <Panel tight title={`Questions · ${name} v${data.version} · ${split}`}>
      {!items.length ? <Empty title="No questions in this split" /> : (
        <div className="scroll" style={{ maxHeight: 300 }}>
          <table className="t">
            <tbody>
              {items.map((i: any) => (
                <tr key={i.item_id}>
                  <td style={{ width: 90 }} className="small">{i.question_number || "—"}</td>
                  <td className={i.hidden ? "muted" : ""}>{i.question_text}</td>
                  <td className="small" style={{ width: 110 }}>{i.subject}</td>
                  <td className="num" style={{ width: 50 }}>{i.marks}</td>
                  <td style={{ width: 70 }}><Badge v={i.split} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="small muted">Hidden test questions stay masked here and in exports unless explicitly revealed (audited).</div>
    </Panel>
  );
}

function RunningExperiments() {
  const ws = useActiveWorkspaceId();
  const { data: exps, reload } = useLoad(() => api.get(`/api/experiments${qs({ workspace_id: ws })}`), [ws]);
  const { data: jobs } = useLoad(() => api.get("/api/jobs?limit=50"), [exps]);
  const { busy, run } = useAction();
  const active = (exps || []).filter((e: any) => ["queued", "running"].includes(e.status));
  useEffect(() => {
    if (!active.length) return;
    const t = setInterval(reload, 2500);
    return () => clearInterval(t);
  }, [active.length, reload]);
  if (!active.length) return null;
  return (
    <Panel tight title="Running">
      <table className="t">
        <tbody>
          {active.map((e: any) => {
            const j = jobs?.find((x: any) => x.id === e.job_id);
            return (
              <tr key={e.id}>
                <td><Link to={`/results/${e.id}`}>{e.name}</Link><div className="small muted">{j?.message}</div></td>
                <td style={{ width: 280 }}><Progress value={j?.progress || 0} total={j?.total} /><span className="small muted">{j?.progress ?? 0} / {j?.total ?? "?"}</span></td>
                <td><Badge v={e.status} /></td>
                <td><button className="btn small" disabled={busy} onClick={() => run(() => api.post(`/api/experiments/${e.id}/cancel?workspace_id=${ws}`), "Cancelling; completed answers are kept").then(reload)}>Cancel</button></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Panel>
  );
}
