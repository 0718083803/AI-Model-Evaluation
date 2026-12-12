import { useState } from "react";
import { api, qs, waitForJob } from "../api";
import { Badge, Conf, Empty, Field, FolderPicker, Loading, Modal, PageHead, Panel, Progress, Tabs, fmt, useAction, useLoad } from "../components/ui";

export default function DocumentLibrary() {
  const [root, setRoot] = useState("");
  const [job, setJob] = useState<any>(null);
  const [filter, setFilter] = useState({ q: "", doc_type: "", review_status: "" });
  const [open, setOpen] = useState<string | null>(null);
  const { data: meta } = useLoad(() => api.get("/api/documents/meta"));
  const { data: settings, reload: reloadSettings } = useLoad(() => api.get("/api/settings"));
  const { data: docs, error, reload } = useLoad(() => api.get(`/api/documents${qs(filter)}`), [filter]);
  const { busy, run } = useAction();

  const scan = (r: string) =>
    run(async () => {
      const { job_id } = await api.post("/api/documents/scan", { root: r });
      const j = await waitForJob(job_id, setJob);
      setJob(j);
      reload();
      if (j.status !== "completed") throw new Error(j.error || j.message);
    }, "Scan complete");

  const label = (t: string) => meta?.doc_types.find((d: any) => d.value === t)?.label || t;

  const allow = (r: string) =>
    run(() => api.post("/api/documents/roots", { root: r }), "Folder permitted for scanning").then(reloadSettings);

  const permitted = (r: string) => (settings?.document_roots || []).some((x: string) => x === r);

  return (
    <>
      <PageHead
        title="Document Library"
        desc="Catalogue textbooks, past papers, marking schemes and notes. Files are read in place and never moved or modified. Only folders you explicitly permit can be scanned."
      />
      <Panel title="Import folder">
        <Field label="Source folder (scanned recursively)" hint="Supported: PDF (text or scanned via OCR), DOCX, TXT, Markdown, CSV, PNG/JPG. Legacy .doc files are catalogued but not parsed. Add the folder as permitted before scanning.">
          <FolderPicker value={root} onChange={setRoot} />
        </Field>
        <div className="row">
          <button className="btn primary" disabled={!root || busy || !permitted(root)} onClick={() => scan(root)}>Scan & classify</button>
          {root && !permitted(root) && <button className="btn" disabled={busy} onClick={() => allow(root)}>Add as permitted folder</button>}
          {(settings?.document_roots || []).map((r: string) => (
            <button key={r} className="btn small" disabled={busy} onClick={() => scan(r)} title="Rescan (only new or changed files are processed)">↻ {r}</button>
          ))}
        </div>
        {root && !permitted(root) && <div className="note small" style={{ marginTop: 8 }}>This folder is not permitted yet. Permitting it is an explicit action; files are read in place and never moved.</div>}
        {job && ["queued", "running"].includes(job.status) && (
          <div style={{ marginTop: 10 }}>
            <div className="small muted">{job.message}</div>
            <Progress value={job.progress} total={job.total} />
          </div>
        )}
        {job?.result && <div className="small muted" style={{ marginTop: 8 }}>Last scan: {job.result.files} files · {job.result.new} new · {job.result.updated} changed · {job.result.processed} processed</div>}
      </Panel>

      <Panel
        tight
        title={`Documents (${docs?.length ?? 0})`}
        actions={
          <div className="row inline">
            <input placeholder="Filter filename" value={filter.q} onChange={(e) => setFilter({ ...filter, q: e.target.value })} />
            <select value={filter.doc_type} onChange={(e) => setFilter({ ...filter, doc_type: e.target.value })}>
              <option value="">All types</option>
              {meta?.doc_types.map((d: any) => <option key={d.value} value={d.value}>{d.label}</option>)}
            </select>
            <select value={filter.review_status} onChange={(e) => setFilter({ ...filter, review_status: e.target.value })}>
              <option value="">Any review status</option><option value="pending">Pending</option><option value="approved">Approved</option><option value="rejected">Rejected</option>
            </select>
          </div>
        }
      >
        {!docs ? <Loading error={error} /> : !docs.length ? (
          <Empty title="No documents yet">Choose your study-materials folder above and scan it.</Empty>
        ) : (
          <div className="scroll" style={{ maxHeight: 640 }}>
            <table className="t">
              <thead>
                <tr><th>File</th><th>Type</th><th>Subject</th><th>Level</th><th>Year</th><th>Confidence</th><th>Text</th><th>Permission</th><th>Review</th><th className="num">Qs</th></tr>
              </thead>
              <tbody>
                {docs.map((d: any) => {
                  const c = d.classification || {};
                  return (
                    <tr key={d.id} className="click" onClick={() => setOpen(d.id)}>
                      <td>{d.filename}{d.duplicate_of && <> <Badge v="duplicate" tone="warn" /></>}<div className="muted small">{d.page_count ?? "?"} pages · {fmt.mb(d.size_bytes)}</div></td>
                      <td>{label(c.doc_type)} {c.method === "manual" && <Badge v="manual" tone="info" />}</td>
                      <td>{c.subject || <span className="muted">—</span>}</td>
                      <td>{c.level || <span className="muted">—</span>}</td>
                      <td>{c.exam_year || <span className="muted">—</span>}</td>
                      <td><Conf v={c.confidence} /></td>
                      <td><Badge v={d.extraction_status} /> <span className="muted small">{d.text_kind}</span></td>
                      <td><Badge v={d.provenance?.permission_status || "UNKNOWN"} tone={["PERMISSION_GRANTED", "ORIGINAL_USER_CREATED", "PUBLIC_DOMAIN", "OTHER_VERIFIED_LICENCE"].includes(d.provenance?.permission_status) ? "ok" : d.provenance?.permission_status === "RESTRICTED" ? "bad" : "warn"} /></td>
                      <td><Badge v={d.review_status} /></td>
                      <td className="num">{d.question_count || ""}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
      {open && <DocumentDetail id={open} meta={meta} onClose={() => (setOpen(null), reload())} />}
    </>
  );
}

function DocumentDetail({ id, meta, onClose }: { id: string; meta: any; onClose: () => void }) {
  const { data: d, error, reload } = useLoad(() => api.get(`/api/documents/${id}`), [id]);
  const [tab, setTab] = useState("classification");
  const [page, setPage] = useState(1);
  const { data: pageData } = useLoad(() => (d?.pages?.length ? api.get(`/api/documents/${id}/pages/${page}`) : Promise.resolve(null)), [id, page, d?.pages?.length]);
  const { busy, run } = useAction();
  const [cls, setCls] = useState<any>(null);
  const [prov, setProv] = useState<any>(null);

  if (!d) return <Modal title="Document" onClose={onClose}><Loading error={error} /></Modal>;
  const c = cls ?? { ...(d.classification || {}) };
  const p = prov ?? { ...(d.provenance || {}) };
  const fc = d.classification?.field_confidence || {};

  const tri = (v: boolean | null | undefined) => (v === true ? "yes" : v === false ? "no" : "");
  const fromTri = (s: string) => (s === "yes" ? true : s === "no" ? false : null);

  return (
    <Modal
      title={d.filename}
      onClose={onClose}
      footer={
        <>
          <a className="btn" href={`/api/documents/${id}/file`} target="_blank" rel="noreferrer">Open original</a>
          <span className="spacer" />
          <button className="btn danger" disabled={busy} onClick={() => run(() => api.post(`/api/documents/${id}/review`, { decision: "reject" }), "Rejected").then(onClose)}>Reject</button>
          <button className="btn primary" disabled={busy} onClick={() => run(() => api.post(`/api/documents/${id}/review`, { decision: "approve" }), "Approved for Dataset Studio").then(onClose)}>Approve</button>
        </>
      }
    >
      <div className="row small muted" style={{ marginBottom: 10 }}>
        <span className="mono">{d.path}</span> · sha256 <span className="mono">{d.sha256.slice(0, 16)}…</span> · <Badge v={d.extraction_status} /> {d.text_kind}
      </div>
      {d.extraction_error && <div className="note warn">{d.extraction_error}</div>}
      <Tabs tabs={[{ id: "classification", label: "Classification" }, { id: "permissions", label: "Provenance & permissions" }, { id: "text", label: `Extracted text (${d.pages.length} pages)` }, { id: "history", label: "History" }]} value={tab} onChange={setTab} />

      {tab === "classification" && (
        <>
          <div className="note">Machine proposals show their confidence. Saving creates a manual classification; the machine proposal is kept in History. Evidence: {Object.entries(d.classification?.evidence?.cues || {}).map(([k, v]: any) => `${k}: ${v.length} cue(s)`).join("; ") || "none"}</div>
          <div className="grid2">
            <Field label={`Document type ${fc.doc_type !== undefined ? `(${Math.round(fc.doc_type * 100)}%)` : ""}`}>
              <select value={c.doc_type || "unknown"} onChange={(e) => setCls({ ...c, doc_type: e.target.value })}>
                {meta?.doc_types.map((t: any) => <option key={t.value} value={t.value}>{t.label}</option>)}
              </select>
            </Field>
            {["title", "subject", "level", "exam_board", "exam_year", "paper_number", "publisher", "author", "language"].map((k) => (
              <Field key={k} label={`${k.replace("_", " ")} ${fc[k] !== undefined ? `(${Math.round(fc[k] * 100)}%)` : ""}`}>
                <input value={c[k] ?? ""} onChange={(e) => setCls({ ...c, [k]: k === "exam_year" ? (e.target.value ? Number(e.target.value) : null) : e.target.value || null })} />
              </Field>
            ))}
          </div>
          <div className="row end">
            <button className="btn primary" disabled={busy || !cls} onClick={() => run(() => api.put(`/api/documents/${id}/classification`, c), "Classification saved").then(() => (setCls(null), reload()))}>Save classification</button>
          </div>
        </>
      )}

      {tab === "permissions" && (
        <>
          <div className="note warn">Being able to download a document publicly is not permission to extract, adapt or redistribute it. Unknown permissions allow private local research only (flagged); nothing is sent to external AI unless “external AI processing” is explicitly permitted here.</div>
          <div className="grid2">
            <Field label="Permission status">
              <select value={p.permission_status} onChange={(e) => setProv({ ...p, permission_status: e.target.value })}>
                {meta?.permission_states.map((s: string) => <option key={s}>{s}</option>)}
              </select>
            </Field>
            <Field label="Licence / copyright"><input value={p.licence ?? ""} onChange={(e) => setProv({ ...p, licence: e.target.value })} /></Field>
            <Field label="Original source (URL, publisher, person)"><input value={p.original_source ?? ""} onChange={(e) => setProv({ ...p, original_source: e.target.value })} /></Field>
            <Field label="Acquisition date"><input type="date" value={p.acquisition_date ?? ""} onChange={(e) => setProv({ ...p, acquisition_date: e.target.value })} /></Field>
            {[["extraction_permitted", "Question extraction permitted"], ["adaptation_permitted", "Adaptation (generating questions) permitted"], ["redistribution_permitted", "Redistribution permitted"], ["external_processing_permitted", "External AI processing permitted"]].map(([k, l]) => (
              <Field key={k} label={l}>
                <select value={tri(p[k])} onChange={(e) => setProv({ ...p, [k]: fromTri(e.target.value) })}>
                  <option value="">Unknown</option><option value="yes">Yes</option><option value="no">No</option>
                </select>
              </Field>
            ))}
          </div>
          <Field label="Allowed usage / notes"><textarea value={p.allowed_usage ?? ""} onChange={(e) => setProv({ ...p, allowed_usage: e.target.value })} /></Field>
          <div className="row end">
            <button className="btn primary" disabled={busy || !prov} onClick={() => run(() => api.put(`/api/documents/${id}/provenance`, p), "Provenance saved").then(() => (setProv(null), reload()))}>Save provenance</button>
          </div>
        </>
      )}

      {tab === "text" && (
        d.pages.length ? (
          <>
            <div className="row" style={{ marginBottom: 8 }}>
              <button className="btn small" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button>
              <span className="small">Page {page} / {d.pages.length}</span>
              <button className="btn small" disabled={page >= d.pages.length} onClick={() => setPage(page + 1)}>›</button>
              {pageData && <span className="small muted">method: {pageData.method}{pageData.ocr_confidence ? ` (OCR conf ${Math.round(pageData.ocr_confidence * 100)}%)` : ""} · {pageData.image_count} image(s)</span>}
            </div>
            <pre className="text">{pageData?.text || "(no text on this page)"}</pre>
          </>
        ) : <Empty title="No extracted text" />
      )}

      {tab === "history" && (
        <table className="t">
          <thead><tr><th>When</th><th>Method</th><th>Type</th><th>Subject</th><th>Level</th><th>Conf.</th></tr></thead>
          <tbody>
            {d.classification_history.map((h: any) => (
              <tr key={h.id}><td className="small">{fmt.date(h.created_at)}</td><td>{h.method}</td><td>{h.doc_type}</td><td>{h.subject}</td><td>{h.level}</td><td><Conf v={h.confidence} /></td></tr>
            ))}
          </tbody>
        </table>
      )}
    </Modal>
  );
}
