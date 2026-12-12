import { useState } from "react";
import { api } from "../api";
import { Badge, Empty, Field, Loading, PageHead, Panel, fmt, useAction, useLoad } from "../components/ui";

const METRICS = ["load_time_ms", "first_token_ms", "tokens_per_s", "peak_memory_mb", "generated_tokens", "runs", "failures"];

export default function DeviceTesting() {
  const { data: devs, error, reload } = useLoad(() => api.get("/api/devices"));
  const { data: tests, reload: reloadTests } = useLoad(() => api.get("/api/devices/tests/list"));
  const [serial, setSerial] = useState("");
  const [info, setInfo] = useState<any>(null);
  const [f, setF] = useState<any>({ result_path: "", package: "", model_name: "", notes: "", manual: {} });
  const { busy, run } = useAction();
  return (
    <>
      <PageHead title="Device Testing" desc="Measure models on the real Android hardware the companion education app runs on. Desktop numbers do not represent Android performance. This module only reads from the device — it never installs software." />
      <div className="note warn">Status: ADB inspection and result import are implemented but have not yet been verified against a real device and the companion app's (Flutter/llamadart) benchmark mode. Treat this module as experimental until that check is done (see docs/DEVICE_TESTING.md). Metrics the device does not report are stored as “unavailable”, never estimated.</div>
      <div className="split">
        <div>
          <Panel title="Connected devices" actions={<button className="btn small" onClick={reload}>Refresh</button>}>
            {!devs ? <Loading error={error} /> : !devs.adb ? <div className="note">{devs.note}</div> : !devs.devices.length ? <Empty title="No devices">Connect a phone with USB debugging enabled and accept the authorisation prompt on the phone.</Empty> : (
              <table className="t">
                <tbody>
                  {devs.devices.map((d: any) => (
                    <tr key={d.serial} className={`click ${serial === d.serial ? "sel" : ""}`} onClick={() => { setSerial(d.serial); run(() => api.get(`/api/devices/${d.serial}/info`).then(setInfo)); }}>
                      <td className="mono">{d.serial}</td><td>{d.model || ""}</td><td><Badge v={d.state} tone={d.state === "device" ? "ok" : "warn"} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {info && (
              <dl className="kv" style={{ marginTop: 10 }}>
                <dt>Device</dt><dd>{info.manufacturer} {info.model}</dd><dt>Android</dt><dd>{info.android_version} (SDK {info.sdk})</dd>
                <dt>ABI / SoC</dt><dd>{info.abi} · {info.soc || "—"}</dd><dt>Memory</dt><dd>{info.available_mem_mb ?? "?"} MB free of {info.total_mem_mb ?? "?"} MB</dd>
              </dl>
            )}
          </Panel>
          <Panel title="Record a device test">
            <Field label="Companion app result file on the device" hint="JSON written by the app's benchmark mode, e.g. /sdcard/Android/data/<package>/files/bench/result.json"><input value={f.result_path} onChange={(e) => setF({ ...f, result_path: e.target.value })} /></Field>
            <Field label="App package (to read memory after the test)"><input value={f.package} onChange={(e) => setF({ ...f, package: e.target.value })} placeholder="com.example.studyapp" /></Field>
            <Field label="Model name"><input value={f.model_name} onChange={(e) => setF({ ...f, model_name: e.target.value })} /></Field>
            <h3>Or enter numbers shown by the app</h3>
            <div className="grid3">
              {METRICS.map((m) => <Field key={m} label={m}><input type="number" value={f.manual[m] ?? ""} onChange={(e) => setF({ ...f, manual: { ...f.manual, [m]: e.target.value === "" ? undefined : Number(e.target.value) } })} /></Field>)}
            </div>
            <Field label="Notes"><textarea value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
            <button className="btn primary" disabled={!serial || busy} onClick={() => run(() => api.post("/api/devices/tests", {
              serial, result_path: f.result_path || null, package: f.package || null, model_name: f.model_name || null, notes: f.notes || null,
              manual_results: Object.keys(f.manual).length ? f.manual : null,
            }), "Device test recorded").then(reloadTests)}>Record test</button>
          </Panel>
        </div>
        <Panel tight title="Device test history">
          {!tests?.length ? <Empty title="No device tests yet" /> : (
            <table className="t">
              <thead><tr><th>When</th><th>Device</th><th>Model</th><th>Source</th><th className="num">Load ms</th><th className="num">TTFT ms</th><th className="num">tok/s</th><th className="num">Peak MB</th></tr></thead>
              <tbody>
                {tests.map((t: any) => {
                  const m = t.results?.metrics || {};
                  const v = (k: string) => (m[k]?.available ? fmt.n(m[k].value) : <span className="muted">n/a</span>);
                  return <tr key={t.id}><td className="small">{fmt.date(t.created_at)}</td><td>{t.device_model}<div className="small muted">Android {t.android_version}</div></td><td>{t.model_name || "—"}</td><td className="small">{t.results?.source}</td><td className="num">{v("load_time_ms")}</td><td className="num">{v("first_token_ms")}</td><td className="num">{v("tokens_per_s")}</td><td className="num">{v("peak_memory_mb")}</td></tr>;
                })}
              </tbody>
            </table>
          )}
        </Panel>
      </div>
    </>
  );
}
