import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { api } from "./api";
import { ToastProvider } from "./components/ui";
import Dashboard from "./pages/Dashboard";
import ModelLab from "./pages/ModelLab";
import ModelDownloads from "./pages/ModelDownloads";
import DocumentLibrary from "./pages/DocumentLibrary";
import DatasetStudio from "./pages/DatasetStudio";
import BenchmarkStudio from "./pages/BenchmarkStudio";
import EvaluationCentre from "./pages/EvaluationCentre";
import Results from "./pages/Results";
import History from "./pages/History";
import DeviceTesting from "./pages/DeviceTesting";
import Settings from "./pages/Settings";

export const NAV = [
  ["/", "Dashboard"],
  ["/models", "Model Laboratory"],
  ["/downloads", "Model Downloads"],
  ["/documents", "Document Library"],
  ["/dataset", "Dataset Studio"],
  ["/benchmarks", "Benchmark Studio"],
  ["/evaluate", "Evaluation Centre"],
  ["/results", "Results & Leaderboards"],
  ["/history", "Experiment History"],
  ["/devices", "Device Testing"],
  ["/settings", "Settings"],
] as const;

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
            <b>Nexora Eval Lab</b>
            <span>Local model evaluation · 127.0.0.1</span>
          </div>
          <nav>
            {NAV.map(([to, label], i) => (
              <NavLink key={to} to={to} end={to === "/"}>
                <span className="ix">{String(i + 1).padStart(2, "0")}</span>
                {label}
              </NavLink>
            ))}
          </nav>
          <ActiveJobs />
        </aside>
        <main className="main">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/models" element={<ModelLab />} />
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
