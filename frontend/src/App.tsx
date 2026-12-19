import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { api } from "./api";
import { useLoad, ToastProvider } from "./components/ui";
import { setActiveWorkspace, useActiveWorkspaceId, WORKSPACES_CHANGED } from "./workspace";
import Dashboard from "./pages/Dashboard";
import Workspaces from "./pages/Workspaces";
import Datasets from "./pages/Datasets";
import Experiments from "./pages/Experiments";
import ExperimentDetail from "./pages/ExperimentDetail";
import Comparisons from "./pages/Comparisons";
import HumanReview from "./pages/HumanReview";
import Analytics from "./pages/Analytics";
import Reports from "./pages/Reports";
import ModelLab from "./pages/ModelLab";
import ModelDownloads from "./pages/ModelDownloads";
import DocumentLibrary from "./pages/DocumentLibrary";
import DatasetStudio from "./pages/DatasetStudio";
import BenchmarkStudio from "./pages/BenchmarkStudio";
import EvaluationCentre from "./pages/EvaluationCentre";
import SubjectBenchmarks from "./pages/SubjectBenchmarks";
import RemoteCloud from "./pages/RemoteCloud";
import Results from "./pages/Results";
import History from "./pages/History";
import DeviceTesting from "./pages/DeviceTesting";
import Settings from "./pages/Settings";

export const NAV: { group: string; items: [string, string][] }[] = [
  {
    group: "Platform",
    items: [
      ["/", "Dashboard"],
      ["/workspaces", "Workspaces"],
      ["/datasets", "Datasets"],
      ["/models", "Models"],
      ["/experiments", "Dataset experiments"],
      ["/subject-benchmarks", "Subject benchmarks"],
      ["/remote-cloud", "Remote cloud"],
      ["/comparisons", "Comparisons"],
      ["/evaluate", "Benchmark evaluation"],
      ["/human-review", "Human Review"],
      ["/analytics", "Analytics"],
      ["/reports", "Reports"],
      ["/settings", "Settings"],
    ],
  },
  {
    group: "Education tools",
    items: [
      ["/downloads", "Model Downloads"],
      ["/documents", "Document Library"],
      ["/dataset", "Dataset Studio"],
      ["/benchmarks", "Benchmark Studio"],
      ["/results", "Results & Leaderboards"],
      ["/history", "Experiment History"],
      ["/devices", "Device Testing"],
    ],
  },
];

function WorkspaceSwitch() {
  const active = useActiveWorkspaceId();
  const { data, reload } = useLoad(() => api.get("/api/workspaces"));
  const workspaces = (data || []).filter((w: any) => !w.archived_at);
  useEffect(() => {
    if (!data || active) return;
    const def = data.find((w: any) => w.is_default) || data[0];
    if (def) setActiveWorkspace(def.id);
  }, [data, active]);
  useEffect(() => {
    const h = () => reload();
    window.addEventListener(WORKSPACES_CHANGED, h);
    return () => window.removeEventListener(WORKSPACES_CHANGED, h);
  }, [reload]);
  return (
    <div className="ws">
      <label htmlFor="ws-select">Workspace</label>
      <select id="ws-select" value={active} onChange={(e) => setActiveWorkspace(e.target.value)} aria-label="Active workspace">
        {!active && <option value="">Select…</option>}
        {workspaces.map((w: any) => (
          <option key={w.id} value={w.id}>{w.name}{w.is_default ? " (default)" : ""}</option>
        ))}
      </select>
      <NavLink className="wslink" to="/workspaces">Manage workspaces</NavLink>
    </div>
  );
}

function ActiveJobs() {
  const [jobs, setJobs] = useState<any[]>([]);
  useEffect(() => {
    let live = true;
    const tick = () =>
      api
        .get("/api/jobs?limit=20")
        .then((j) => live && setJobs(j.filter((x: any) => ["queued", "running"].includes(x.status))))
        .catch(() => {});
    tick();
    const t = setInterval(tick, 2500);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, []);
  if (!jobs.length) return null;
  return (
    <div className="jobs">
      <div style={{ color: "#fff", marginBottom: 6 }}>Background jobs ({jobs.length})</div>
      {jobs.slice(0, 4).map((j) => (
        <div key={j.id} style={{ marginBottom: 6 }}>
          <div style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{j.message || j.kind}</div>
          <div className="progress" style={{ background: "#1f2b38" }}>
            <div style={{ width: `${j.total ? Math.min(100, (100 * j.progress) / j.total) : 5}%` }} />
          </div>
        </div>
      ))}
    </div>
  );
}

export default function App() {
  return (
    <ToastProvider>
      <div className="shell">
        <aside className="side">
          <div className="brand">
            <b>Eval Lab</b>
            <span>Local evaluation platform · 127.0.0.1</span>
          </div>
          <WorkspaceSwitch />
          <nav>
            {NAV.map((g) => (
              <div key={g.group}>
                <div className="navgroup">{g.group}</div>
                {g.items.map(([to, label], i) => (
                  <NavLink key={to} to={to} end={to === "/"}>
                    <span className="ix">{String(i + 1).padStart(2, "0")}</span>
                    {label}
                  </NavLink>
                ))}
              </div>
            ))}
          </nav>
          <ActiveJobs />
        </aside>
        <main className="main">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/workspaces" element={<Workspaces />} />
            <Route path="/datasets" element={<Datasets />} />
            <Route path="/datasets/:id" element={<Datasets />} />
            <Route path="/models" element={<ModelLab />} />
            <Route path="/experiments" element={<Experiments />} />
            <Route path="/experiments/:id" element={<ExperimentDetail />} />
            <Route path="/subject-benchmarks" element={<SubjectBenchmarks />} />
            <Route path="/remote-cloud" element={<RemoteCloud />} />
            <Route path="/comparisons" element={<Comparisons />} />
            <Route path="/human-review" element={<HumanReview />} />
            <Route path="/analytics" element={<Analytics />} />
            <Route path="/reports" element={<Reports />} />
            <Route path="/downloads" element={<ModelDownloads />} />
            <Route path="/documents" element={<DocumentLibrary />} />
            <Route path="/dataset" element={<DatasetStudio />} />
            <Route path="/benchmarks" element={<BenchmarkStudio />} />
            <Route path="/evaluate" element={<EvaluationCentre />} />
            <Route path="/results" element={<Results />} />
            <Route path="/results/:id" element={<Results />} />
            <Route path="/history" element={<History />} />
            <Route path="/devices" element={<DeviceTesting />} />
            <Route path="/settings" element={<Settings />} />
          </Routes>
        </main>
      </div>
    </ToastProvider>
  );
}
