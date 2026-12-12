import { Link } from "react-router-dom";
import { api, qs } from "../api";
import { Badge, Empty, Loading, PageHead, Panel, fmt, useLoad } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

export default function Dashboard() {
  const ws = useActiveWorkspaceId();
  const { data: s, error } = useLoad(() => api.get("/api/system/status"));
  const { data: best } = useLoad(() => api.get(`/api/leaderboards/overall${qs({ workspace_id: ws })}`), [ws]);
  const { data: ov } = useLoad(() => (ws ? api.get(`/api/workspaces/${ws}/analytics`) : Promise.resolve(null)), [ws]);
  if (!s) return <Loading error={error} />;
  const c = s.counts;
  const hw = s.hardware;
  const cap = s.capabilities;
  const top = (best?.groups || []).flatMap((g: any) => g.ranked.slice(0, 3).map((e: any) => ({ ...e, benchmarks: g.benchmarks })));
  return (
    <>
      <PageHead title="Dashboard" desc="Overview of the active workspace, models, documents, benchmarks and experiments on this computer.">
        <Link className="btn" to="/datasets">Import dataset</Link>
        <Link className="btn" to="/documents">Import documents</Link>
        <Link className="btn" to="/downloads">Discover models</Link>
        <Link className="btn primary" to="/experiments">New experiment</Link>
        <Link className="btn" to="/results">Compare models</Link>
      </PageHead>

      <div className="stats">
        <Stat k="Registered models" v={c.models_registered} s={`${c.models_installed} local GGUF · ${c.models_verified} verified`} />
        <Stat k="Documents" v={c.documents} s={`${c.documents_pending_review} awaiting review`} />
        <Stat k="Approved questions" v={c.questions_approved} s={`${c.questions_pending_review} pending review · ${c.questions_total} total`} />
        <Stat k="Benchmark suites" v={c.benchmark_suites} s={`${c.benchmark_versions_published} published versions`} />
        <Stat k="Experiments" v={c.experiments_completed} s={`${c.experiments_running} running/queued`} />
        <Stat k="Background jobs" v={c.jobs_active} s="active" />
      </div>

      <div className="split">
        <div>
          <Panel title="Best-performing models (overall leaderboard)" actions={<Link to="/results?tab=leaderboards">All leaderboards</Link>}>
            {top.length ? (
              <table className="t">
                <thead><tr><th>#</th><th>Model</th><th className="num">Score</th><th className="num">n</th><th>Benchmarks</th></tr></thead>
                <tbody>
                  {top.map((e: any) => (
                    <tr key={e.experiment_id + e.model_id}>
                      <td>{e.rank}</td>
                      <td>{e.model_name} <span className="muted small">{e.quantization}</span></td>
                      <td className="num">{fmt.pct(e.value)}</td>
                      <td className="num">{e.sample_size}</td>
                      <td className="small">{e.benchmarks.join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <Empty title="No ranked results yet">Run an experiment on a published benchmark to populate leaderboards.</Empty>
            )}
          </Panel>
          <Panel title="Recent experiments">
            {s.recent_experiments.length ? (
              <table className="t">
                <tbody>
                  {s.recent_experiments.map((e: any) => (
                    <tr key={e.id}>
                      <td><Link to={e.kind === "dataset" ? `/experiments/${e.id}` : `/results/${e.id}`}>{e.name}</Link></td>
                      <td><Badge v={e.status} /></td>
                      <td className="muted small">{fmt.date(e.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <Empty title="No experiments yet" />
            )}
          </Panel>
        </div>
        <div>
          <Panel title="Active workspace" actions={<Link to="/workspaces">Switch</Link>}>
            {!ov ? <div className="muted small">Select a workspace to see its datasets and experiments.</div> : (
              <dl className="kv">
                <dt>Name</dt><dd><b>{ov.workspace?.name}</b> <span className="badge info">{ov.workspace?.kind}</span></dd>
                <dt>Datasets</dt><dd>{ov.datasets?.total ?? 0} · {ov.datasets?.records ?? 0} records</dd>
                <dt>Experiments</dt><dd>{ov.experiments?.total ?? 0} · {ov.experiments?.completed ?? 0} completed</dd>
                <dt>Responses</dt><dd>{ov.experiments?.responses ?? 0}</dd>
              </dl>
            )}
            <div className="row" style={{ marginTop: 10 }}>
              <Link className="btn small" to="/datasets">Datasets</Link>
              <Link className="btn small" to="/experiments">Experiments</Link>
              <Link className="btn small" to="/analytics">Analytics</Link>
            </div>
          </Panel>
          <Panel title="This computer">
            <dl className="kv">
              <dt>OS</dt><dd>{hw.os} ({hw.machine})</dd>
              <dt>CPU</dt><dd>{hw.processor || "—"} · {hw.cpu_physical} cores / {hw.cpu_logical} threads</dd>
              <dt>RAM</dt><dd>{(hw.ram_available_mb / 1024).toFixed(1)} GB free of {(hw.ram_total_mb / 1024).toFixed(1)} GB</dd>
              <dt>Model storage</dt><dd>{hw.models_disk_free_mb ? `${(hw.models_disk_free_mb / 1024).toFixed(0)} GB free` : "—"}</dd>
              <dt>GPU</dt><dd className="small muted">{hw.gpu}</dd>
            </dl>
          </Panel>
          <Panel title="Capabilities">
            <Cap ok={cap.llama_server.available} label="llama.cpp runtime" detail={cap.llama_server.detail} />
            <Cap ok={cap.ocr.available} label="OCR (Tesseract)" detail={cap.ocr.detail} />
            <Cap ok={cap.judge_configured} label="Evaluation judge" detail={cap.judge_configured ? "configured" : "not configured: subjective answers wait for human marking"} />
            <Cap ok={cap.external_ai_enabled} label="External AI" detail={cap.external_ai_enabled ? "enabled (permission-checked per document)" : "disabled: nothing leaves this computer"} neutral />
            <Cap ok={cap.adb.available} label="Android ADB" detail={cap.adb.detail} />
            <div className="small muted" style={{ marginTop: 8 }}>Secrets: {cap.secret_store} · data: <span className="mono">{s.data_dir}</span> · schema v{s.schema_version} · app {s.version}</div>
          </Panel>
        </div>
      </div>
    </>
  );
}

function Stat({ k, v, s }: { k: string; v: any; s?: string }) {
  return (
    <div className="stat">
      <div className="k">{k}</div>
      <div className="v">{v}</div>
      {s && <div className="s">{s}</div>}
    </div>
  );
}

function Cap({ ok, label, detail, neutral }: { ok: boolean; label: string; detail: string; neutral?: boolean }) {
  return (
    <div style={{ display: "flex", gap: 8, padding: "5px 0", borderBottom: "1px solid var(--line-2)", fontSize: 13 }}>
      <span className={`dot ${ok ? "ok" : neutral ? "" : "warn"}`} style={{ marginTop: 5 }} />
      <div><b style={{ fontWeight: 500 }}>{label}</b> <span className="muted small">{detail}</span></div>
    </div>
  );
}
