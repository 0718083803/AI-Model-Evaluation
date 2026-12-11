import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { api } from "../api";

// ------------------------------------------------------------------ data loading
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []): { data: T | null; error: string | null; loading: boolean; reload: () => void } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [n, setN] = useState(0);
  useEffect(() => {
    let live = true;
    setLoading(true);
    fn()
      .then((d) => live && (setData(d), setError(null)))
      .catch((e) => live && setError(String(e.message || e)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, n]);
  return { data, error, loading, reload: useCallback(() => setN((x) => x + 1), []) };
}

// ------------------------------------------------------------------ toast
const ToastCtx = createContext<(msg: string, bad?: boolean) => void>(() => {});
export function ToastProvider({ children }: { children: ReactNode }) {
  const [t, setT] = useState<{ msg: string; bad: boolean } | null>(null);
  const show = useCallback((msg: string, bad = false) => {
    setT({ msg, bad });
    setTimeout(() => setT(null), bad ? 7000 : 3500);
  }, []);
  return (
    <ToastCtx.Provider value={show}>
      {children}
      {t && <div className={`toast ${t.bad ? "bad" : ""}`} role="status">{t.msg}</div>}
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

/** Wraps an async action with busy state and error toast. */
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const run = useCallback(
    async <T,>(fn: () => Promise<T>, ok?: string): Promise<T | undefined> => {
      setBusy(true);
      try {
        const r = await fn();
        if (ok) toast(ok);
        return r;
      } catch (e: any) {
        toast(String(e.message || e), true);
        return undefined;
      } finally {
        setBusy(false);
      }
    },
    [toast],
  );
  return { busy, run };
}

// ------------------------------------------------------------------ layout bits
export function PageHead({ title, desc, children }: { title: string; desc?: ReactNode; children?: ReactNode }) {
  return (
    <div className="pagehead">
      <div>
        <h1>{title}</h1>
        {desc && <p>{desc}</p>}
      </div>
      <div className="row">{children}</div>
    </div>
  );
}

export function Panel({ title, actions, children, tight }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; tight?: boolean }) {
  return (
    <section className={`panel ${tight ? "tight" : ""}`}>
      {title && (
        <div className="ph" style={tight ? undefined : { margin: "-14px -16px 12px" }}>
          <h2>{title}</h2>
          <div className="row">{actions}</div>
        </div>
      )}
      {children}
    </section>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <b>{title}</b>
      {children}
    </div>
  );
}

export function Loading({ error }: { error?: string | null }) {
  return error ? <div className="note bad">{error}</div> : <div className="empty">Loading…</div>;
}

const TONE: Record<string, string> = {
  APPROVED: "ok", completed: "ok", correct: "ok", approved: "ok", extracted: "ok", test_prompt_ok: "ok", load_ok: "ok", published: "ok",
  likely_ok: "ok", present: "ok", recorded: "ok",
  installed: "ok", runtime_loaded: "ok", sha256_verified: "ok", verified: "ok",
  PENDING_REVIEW: "warn", GENERATED: "warn", NEEDS_REVISION: "warn", pending: "warn", partially_correct: "warn", pending_review: "warn",
  accepted: "ok", needs_correction: "warn",
  queued: "info", running: "info", draft: "info", DRAFT: "info", metadata_ok: "info", probably_ok: "info", partial: "warn", needs_ocr: "warn",
  tight: "warn", unverified: "warn", completed_with_failures: "warn", interrupted: "warn", cancelled: "warn",
  size_only: "warn", integrity_warning: "warn", not_verified: "warn", paused: "warn", verifying: "info", installing: "info",
  downloading: "info", not_downloaded: "info", remote: "info",
  REJECTED: "bad", RETIRED: "", failed: "bad", incorrect: "bad", rejected: "bad", timeout: "bad", runtime_failure: "bad",
  evaluation_failure: "bad", unanswered: "bad", insufficient_ram: "bad", unsupported_format: "bad", checksum_mismatch: "bad", load_failed: "bad",
  corrupted: "bad", mismatch: "bad", invalid_gguf: "bad", file_lock: "bad", network: "bad", db_error: "bad", bad_checksum: "bad",
};
export function Badge({ v, tone }: { v: ReactNode; tone?: string }) {
  const t = tone ?? (typeof v === "string" ? TONE[v] : "") ?? "";
  return <span className={`badge ${t}`}>{typeof v === "string" ? v.replace(/_/g, " ") : v}</span>;
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="f">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  );
}

export function Modal({ title, onClose, children, footer }: { title: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-label={typeof title === "string" ? title : undefined}>
        <div className="mh">
          <h2 style={{ margin: 0 }}>{title}</h2>
          <button className="btn small" onClick={onClose}>Close</button>
        </div>
        <div className="mb">{children}</div>
        {footer && <div className="mf">{footer}</div>}
      </div>
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: string }[]; value: string; onChange: (id: string) => void }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} className={value === t.id ? "on" : ""} onClick={() => onChange(t.id)}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Progress({ value, total }: { value: number; total?: number | null }) {
  const pct = total ? Math.min(100, (100 * value) / total) : 0;
  return (
    <div className="progress" aria-valuenow={pct} role="progressbar">
      <div style={{ width: `${pct}%` }} />
    </div>
  );
}

export function Bars({ items, max = 100, unit = "%" }: { items: { label: string; value: number | null; note?: string }[]; max?: number; unit?: string }) {
  if (!items.length) return <Empty title="No data" />;
  return (
    <div className="bars">
      {items.map((it) => (
        <div className="bar" key={it.label} title={it.note}>
          <span className="lbl">{it.label}</span>
          <div className="track">{it.value !== null && <div className="fill" style={{ width: `${Math.max(0, Math.min(100, (100 * it.value) / max))}%` }} />}</div>
          <span className="num">{it.value === null ? "—" : `${it.value}${unit}`}</span>
        </div>
      ))}
    </div>
  );
}

export const fmt = {
  n: (v: any, d = 1) => (v === null || v === undefined || v === "" ? "—" : typeof v === "number" ? (Number.isInteger(v) ? String(v) : v.toFixed(d)) : String(v)),
  mb: (bytes?: number | null) => (bytes ? `${(bytes / 1048576).toFixed(bytes > 1e9 ? 0 : 1)} MB` : "—"),
  gb: (bytes?: number | null) => (bytes ? `${(bytes / 1e9).toFixed(2)} GB` : "—"),
  params: (n?: number | null) => (n ? (n >= 1e9 ? `${(n / 1e9).toFixed(2)}B` : `${(n / 1e6).toFixed(0)}M`) : "—"),
  date: (s?: string | null) => (s ? new Date(s + (s.endsWith("Z") ? "" : "Z")).toLocaleString() : "—"),
  pct: (v?: number | null) => (v === null || v === undefined ? "—" : `${v.toFixed(1)}%`),
};

export function Conf({ v }: { v?: number | null }) {
  if (v === null || v === undefined) return <span className="muted">—</span>;
  const tone = v >= 0.8 ? "ok" : v >= 0.55 ? "warn" : "bad";
  return <span className={`badge ${tone}`}>{Math.round(v * 100)}%</span>;
}

/** Folder picker backed by /api/fs/list (directories only). */
export function FolderPicker({ value, onChange }: { value: string; onChange: (p: string) => void }) {
  const [open, setOpen] = useState(false);
  const [cur, setCur] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const go = (p: string) =>
    api
      .get(`/api/fs/list?path=${encodeURIComponent(p)}`)
      .then((d) => (setCur(d), setErr(null)))
      .catch((e) => setErr(e.message));
  return (
    <>
      <div className="row" style={{ flexWrap: "nowrap" }}>
        <input value={value} onChange={(e) => onChange(e.target.value)} placeholder="C:\Users\you\Documents\Study materials" />
        <button className="btn" type="button" onClick={() => (setOpen(true), go(value))}>Browse…</button>
      </div>
      {open && (
        <Modal
          title="Select folder"
          onClose={() => setOpen(false)}
          footer={
            <>
              <span className="mono muted" style={{ marginRight: "auto" }}>{cur?.path || "Drives"}</span>
              <button className="btn primary" disabled={!cur?.path} onClick={() => (onChange(cur.path), setOpen(false))}>Use this folder</button>
            </>
          }
        >
          {err && <div className="note bad">{err}</div>}
          {cur && (
            <div className="scroll" style={{ maxHeight: 420 }}>
              <table className="t">
                <tbody>
                  {cur.parent !== null && cur.parent !== undefined && (
                    <tr className="click" onClick={() => go(cur.parent)}><td>⬑ ..</td></tr>
                  )}
                  {cur.dirs.map((d: string) => (
                    <tr key={d} className="click" onClick={() => go(cur.path ? `${cur.path.replace(/[\\/]$/, "")}${cur.path.includes("\\") || !cur.path ? "\\" : "/"}${d}` : d)}>
                      <td>📁 {d}</td>
                    </tr>
                  ))}
                  {!cur.dirs.length && <tr><td className="muted">No sub-folders</td></tr>}
                </tbody>
              </table>
            </div>
          )}
        </Modal>
      )}
    </>
  );
}
