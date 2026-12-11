import { useMemo, useState } from "react";
import { api, qs, waitForJob } from "../api";
import { BatchesPanel, BulkPanel, ComparisonPanel, ExamAnswerPanel, TextbookBatchPanel } from "./GenerationStudio";
import { Badge, Empty, Field, Loading, Modal, PageHead, Panel, Progress, Tabs, fmt, useAction, useLoad } from "../components/ui";

const STATUS_FILTERS = ["PENDING_REVIEW,GENERATED,NEEDS_REVISION", "APPROVED", "DRAFT", "REJECTED", "RETIRED", ""];

export default function DatasetStudio() {
  const [tab, setTab] = useState("questions");
  const [batch, setBatch] = useState<string | null>(null);
  const openBatch = (id: string) => (setBatch(id), setTab("batches"));
  return (
    <>
      <PageHead title="Dataset Studio" desc="Turn approved documents into benchmark questions. Generated answers and rubrics are drafts for teacher review, never official marking schemes. Only a human can approve a question." />
      <Tabs tabs={[{ id: "questions", label: "Questions & review" }, { id: "exam", label: "From examination papers" }, { id: "answers", label: "Exam answers" }, { id: "textbook", label: "From textbooks" }, { id: "bulk", label: "All documents" }, { id: "batches", label: "Batches" }, { id: "compare", label: "Model comparison" }, { id: "manual", label: "Write a question" }, { id: "import", label: "Import" }]} value={tab} onChange={setTab} />
      {tab === "questions" && <QuestionList />}
      {tab === "exam" && <ExamImport />}
      {tab === "answers" && <ExamAnswerPanel onBatch={openBatch} />}
      {tab === "textbook" && <TextbookBatchPanel onBatch={openBatch} />}
      {tab === "bulk" && <BulkPanel onDone={() => setTab("batches")} />}
      {tab === "batches" && <BatchesPanel focus={batch} />}
      {tab === "compare" && <ComparisonPanel />}
      {tab === "manual" && <ManualQuestion onDone={() => setTab("questions")} />}
      {tab === "import" && <ImportQuestions onDone={() => setTab("questions")} />}
    </>
  );
}

function useApprovedDocs(types: string[]) {
  return useLoad(async () => {
    const docs = await api.get("/api/documents?review_status=approved");
    return docs.filter((d: any) => types.includes(d.classification?.doc_type));
  });
}

function JobBar({ job }: { job: any }) {
  if (!job) return null;
  return (
    <div style={{ marginTop: 10 }}>
      <div className="small muted">{job.message}</div>
      {["queued", "running"].includes(job.status) && <Progress value={job.progress} total={job.total} />}
      {job.result?.errors?.length > 0 && <div className="note warn small">{job.result.errors.slice(0, 5).join(" · ")}</div>}
      {job.status === "failed" && <div className="note bad small">{job.error?.split("\n")[0]}</div>}
    </div>
  );
}

function ExamImport() {
  const { data: docs, error } = useApprovedDocs(["exam_paper"]);
  const [doc, setDoc] = useState("");
  const [result, setResult] = useState<any>(null);
  const { busy, run } = useAction();
  return (
    <Panel title="Extract questions from an examination paper">
      <div className="note">Questions are extracted deterministically: numbering, sub-parts, sections, printed marks, page numbers and paper/year headings are preserved. Anything that cannot be read reliably (missing marks, references to figures, garbled text) is flagged for manual review rather than guessed.</div>
      {!docs ? <Loading error={error} /> : !docs.length ? <Empty title="No approved examination papers">Approve exam papers in the Document Library first.</Empty> : (
        <>
          <Field label="Approved examination paper">
            <select value={doc} onChange={(e) => setDoc(e.target.value)}>
              <option value="">Select…</option>
              {docs.map((d: any) => <option key={d.id} value={d.id}>{d.filename} — {d.classification?.subject || "?"} {d.classification?.exam_year || ""} ({d.provenance?.permission_status})</option>)}
            </select>
          </Field>
          <button className="btn primary" disabled={!doc || busy} onClick={() => run(() => api.post("/api/questions/import-exam", { document_id: doc }).then(setResult))}>Extract questions</button>
          {result && <div className="note" style={{ marginTop: 10 }}>Created {result.created} question(s); {result.skipped_existing} already existed. {result.permission_note}</div>}
        </>
      )}
    </Panel>
  );
}

const QTYPES = ["multiple_choice", "short_answer", "definition", "explanation", "structured", "calculation", "problem_solving", "application", "interpretation"];

function ManualQuestion({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState<any>({ question_text: "", question_type: "short_answer", marks: 2, subject: "", topic: "", level: "", difficulty: "medium" });
  const { busy, run } = useAction();
  return (
    <Panel title="Write a question">
      <Field label="Question text"><textarea value={f.question_text} onChange={(e) => setF({ ...f, question_text: e.target.value })} /></Field>
      <div className="grid3">
        <Field label="Type"><select value={f.question_type} onChange={(e) => setF({ ...f, question_type: e.target.value })}>{QTYPES.map((t) => <option key={t}>{t}</option>)}</select></Field>
        <Field label="Marks"><input type="number" value={f.marks} onChange={(e) => setF({ ...f, marks: Number(e.target.value) })} /></Field>
        <Field label="Subject"><input value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} /></Field>
        <Field label="Topic"><input value={f.topic} onChange={(e) => setF({ ...f, topic: e.target.value })} /></Field>
        <Field label="Level"><input value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })} /></Field>
        <Field label="Difficulty"><select value={f.difficulty} onChange={(e) => setF({ ...f, difficulty: e.target.value })}><option>easy</option><option>medium</option><option>hard</option></select></Field>
      </div>
      <button className="btn primary" disabled={busy || !f.question_text || !f.subject} onClick={() => run(() => api.post("/api/questions", f), "Question created; add its answer and rubric in the review view").then((r) => r && onDone())}>Create</button>
    </Panel>
  );
}

function QuestionList() {
  const [filter, setFilter] = useState({ status: STATUS_FILTERS[0], subject: "", origin: "", q: "", flag: "" });
  const { data, error, reload } = useLoad(() => api.get(`/api/questions${qs({ ...filter, limit: 1000 })}`), [filter]);
  const { data: subjects } = useLoad(() => api.get("/api/documents/subjects/list"));
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<string | null>(null);
  const [job, setJob] = useState<any>(null);
  const { busy, run } = useAction();
  const items = data?.items || [];
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  return (
    <>
      <Panel tight title={`Questions (${data?.total ?? 0})`} actions={
        <div className="row inline">
          <input placeholder="Search text" value={filter.q} onChange={(e) => setFilter({ ...filter, q: e.target.value })} />
          <select value={filter.status} onChange={(e) => setFilter({ ...filter, status: e.target.value })}>
            {STATUS_FILTERS.map((s) => <option key={s} value={s}>{s ? s.split(",")[0].replace("_", " ").toLowerCase() + (s.includes(",") ? " (all unreviewed)" : "") : "all statuses"}</option>)}
          </select>
          <select value={filter.subject} onChange={(e) => setFilter({ ...filter, subject: e.target.value })}>
            <option value="">All subjects</option>{subjects?.map((s: string) => <option key={s}>{s}</option>)}
          </select>
          <select value={filter.origin} onChange={(e) => setFilter({ ...filter, origin: e.target.value })}>
            <option value="">All origins</option><option value="exam_extracted">Exam extracted</option><option value="textbook_generated">Textbook generated</option><option value="manual">Manual</option>
          </select>
          <select value={filter.flag} onChange={(e) => setFilter({ ...filter, flag: e.target.value })}>
            <option value="">Any flags</option><option value="marks_missing">marks missing</option><option value="references_figure_or_table">references figure</option><option value="ANSWER_UNCERTAIN">answer uncertain</option><option value="NEEDS_SOURCE_VISUAL_REVIEW">needs source visual</option><option value="MARKS_NOT_PRINTED">marks not printed</option><option value="permission_unclear">permission unclear</option><option value="subject_expert_review">expert review</option>
          </select>
        </div>
      }>
        <div className="row" style={{ padding: "8px 14px", borderBottom: "1px solid var(--line)" }}>
          <span className="small muted">{sel.size} selected</span>
          <button className="btn small" disabled={!sel.size || busy} onClick={() => run(async () => {
            const r = await api.post("/api/questions/generate-references", { question_ids: [...sel] });
            if (r.job_id) setJob(await waitForJob(r.job_id, setJob));
            else setJob({ status: "completed", message: `Nothing to generate: ${(r.blocked || []).slice(0, 3).join(" · ") || "all selected questions were blocked"}` });
            reload();
          })}>Propose answers & rubrics (local model, default reference model)</button>
          <button className="btn small" disabled={!sel.size || busy} onClick={() => run(() => api.post("/api/questions/validate", { question_ids: [...sel] }), "Validated").then(reload)}>Re-validate</button>
          <button className="btn small danger" disabled={!sel.size || busy} onClick={() => run(() => api.post("/api/questions/bulk-review", { question_ids: [...sel], decision: "reject" }), "Rejected").then(() => (setSel(new Set()), reload()))}>Reject</button>
          <span className="spacer" />
          <span className="small muted">Export (current filters):</span>
          {["csv", "jsonl", "json"].map((fmt) => (
            <a key={fmt} className="btn small" href={`/api/questions/export/${fmt}${qs({ status: filter.status, subject: filter.subject, origin: filter.origin })}`} download>{fmt.toUpperCase()}</a>
          ))}
          <span className="small muted">Approval happens one question at a time in the review view.</span>
        </div>
        {job && <div style={{ padding: "0 14px 10px" }}><JobBar job={job} /></div>}
        {!data ? <Loading error={error} /> : !items.length ? <Empty title="No questions match">Extract from exam papers or generate from textbooks.</Empty> : (
          <div className="scroll" style={{ maxHeight: 620 }}>
            <table className="t">
              <thead><tr>
                <th><input type="checkbox" checked={sel.size === items.length && items.length > 0} onChange={(e) => setSel(e.target.checked ? new Set(items.map((x: any) => x.id)) : new Set())} /></th>
                <th>No.</th><th>Question</th><th>Subject</th><th>Type</th><th className="num">Marks</th><th>Status</th><th>Checks</th>
              </tr></thead>
              <tbody>
                {items.map((x: any) => (
                  <tr key={x.id} className="click">
                    <td onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={sel.has(x.id)} onChange={() => toggle(x.id)} /></td>
                    <td className="small" onClick={() => setOpen(x.id)}>{x.exam_year ? `${x.exam_year} ` : ""}{x.question_number || "—"}<div className="muted">{x.source_filename?.slice(0, 26)}</div></td>
                    <td onClick={() => setOpen(x.id)} style={{ maxWidth: 520 }}>{x.question_text.slice(0, 180)}{x.question_text.length > 180 ? "…" : ""}</td>
                    <td onClick={() => setOpen(x.id)}>{x.subject}</td>
                    <td onClick={() => setOpen(x.id)} className="small">{x.question_type.replace(/_/g, " ")}</td>
                    <td onClick={() => setOpen(x.id)} className="num">{x.marks ?? <span className="err">?</span>}</td>
                    <td onClick={() => setOpen(x.id)}><Badge v={x.status} /></td>
                    <td onClick={() => setOpen(x.id)}>
                      {x.validation?.errors ? <Badge v={`${x.validation.errors} error(s)`} tone="bad" /> : x.has_answer ? <Badge v="valid" tone="ok" /> : null}{" "}
                      {!x.has_answer && <Badge v="no answer" tone="warn" />}
                      {x.flags?.slice(0, 2).map((f: string) => <Badge key={f} v={f} tone="warn" />)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
      {open && <QuestionReview id={open} onClose={() => (setOpen(null), reload())} next={() => {
        const i = items.findIndex((x: any) => x.id === open);
        setOpen(items[i + 1]?.id ?? null);
        reload();
      }} />}
    </>
  );
}

function QuestionReview({ id, onClose, next }: { id: string; onClose: () => void; next: () => void }) {
  const { data: q, error, reload } = useLoad(() => api.get(`/api/questions/${id}`), [id]);
  const [edit, setEdit] = useState<any>(null);
  const [ans, setAns] = useState<any>(null);
  const [comment, setComment] = useState("");
  const { busy, run } = useAction();
  const a0 = q?.answers?.[0];
  const r0 = q?.rubrics?.[0];
  const answerForm = useMemo(() => ans ?? (q ? {
    reference_answer: a0?.answer_text || "", working: a0?.working || "", correct_option: a0?.correct_option || "",
    numeric_answer: a0?.numeric_answer ?? "", unit: a0?.unit || "", acceptable_alternatives: (a0?.alternatives || []).join("\n"),
    common_misconceptions: (a0?.misconceptions || []).join("\n"), rubric_mode: r0?.mode || "all",
    rubric: (r0?.criteria || []).map((c: any) => `${c.marks} | ${c.description}`).join("\n"),
  } : null), [ans, q, a0, r0]);

  if (!q) return <Modal title="Question" onClose={onClose}><Loading error={error} /></Modal>;
  const e = edit ?? { question_text: q.question_text, marks: q.marks, subject: q.subject, topic: q.topic, level: q.level, difficulty: q.difficulty, question_type: q.question_type, auto_scorable: q.auto_scorable, has_diagram: q.has_diagram, learning_objective: q.learning_objective };
  const decide = (decision: string) => run(() => api.post(`/api/questions/${id}/review`, { decision, comment: comment || null }), `Decision: ${decision}`).then((r) => r && (decision === "approve" ? next() : reload()));
  const saveAnswer = () => run(() => {
    const f = answerForm;
    const rubric = (f.rubric as string).split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
      const m = l.match(/^([\d.]+)\s*\|\s*(.+)$/);
      if (!m) throw new Error(`Rubric line must look like "1 | description": ${l}`);
      return { marks: Number(m[1]), description: m[2] };
    });
    return api.put(`/api/questions/${id}/answer`, {
      reference_answer: f.reference_answer, working: f.working || null, correct_option: f.correct_option || null,
      numeric_answer: f.numeric_answer === "" ? null : Number(f.numeric_answer), unit: f.unit || null,
      acceptable_alternatives: (f.acceptable_alternatives as string).split("\n").filter(Boolean),
      common_misconceptions: (f.common_misconceptions as string).split("\n").filter(Boolean), rubric_mode: f.rubric_mode, rubric,
    });
  }, "Answer & rubric saved (new version)").then(() => (setAns(null), reload()));

  return (
    <Modal title={<>Review {q.question_number || ""} <Badge v={q.human_review_status || q.status} /> {q.record_label && <Badge v={q.record_label} tone={q.record_label === "SOURCE_EXAM_QUESTION" ? "ok" : undefined} />}</>} onClose={onClose} footer={
      <>
        <input placeholder="Review comment (optional)" value={comment} onChange={(ev) => setComment(ev.target.value)} style={{ maxWidth: 320 }} />
        <span className="spacer" />
        {q.flags?.includes("NEEDS_SOURCE_VISUAL_REVIEW") && <button className="btn" disabled={busy} title="Requires a comment describing what you checked in the original paper" onClick={() => decide("visual_reviewed")}>Visual checked &amp; transcribed</button>}
        {q.flags?.includes("ANSWER_UNCERTAIN") && <button className="btn" disabled={busy} title="Requires a comment saying how the answer was checked" onClick={() => decide("clear_uncertain")}>Answer checked</button>}
        <button className="btn" disabled={busy} onClick={() => decide("regenerate")}>Regenerate answer</button>
        <button className="btn" disabled={busy} onClick={() => decide("expert_review")}>Flag for subject expert</button>
        <button className="btn" disabled={busy} onClick={() => decide("needs_revision")}>Needs revision</button>
        <button className="btn danger" disabled={busy} onClick={() => decide("reject")}>Reject</button>
        <button className="btn primary" disabled={busy} onClick={() => decide("approve")}>Approve</button>
      </>
    }>
      {(q.validation?.issues || []).length > 0 && (
        <div className={`note ${q.validation.errors ? "bad" : "warn"}`}>
          {q.validation.issues.map((i: any, k: number) => <div key={k}><b>{i.severity}</b> · {i.message}</div>)}
        </div>
      )}
      {q.flags?.length > 0 && <div className="row" style={{ marginBottom: 10 }}>{q.flags.map((f: string) => <Badge key={f} v={f} tone="warn" />)}</div>}
      <div className="split">
        <div>
          <h3>Question</h3>
          {q.stem_context && <div className="note small">Shared stem: {q.stem_context}</div>}
          <Field label="Question text"><textarea value={e.question_text} onChange={(ev) => setEdit({ ...e, question_text: ev.target.value })} /></Field>
          {q.options && <div className="small" style={{ marginBottom: 8 }}>{Object.entries(q.options).map(([k, v]: any) => <div key={k}><b>{k}</b> {v}</div>)}</div>}
          <div className="grid3">
            <Field label="Marks"><input type="number" value={e.marks ?? ""} onChange={(ev) => setEdit({ ...e, marks: ev.target.value === "" ? null : Number(ev.target.value) })} /></Field>
            <Field label="Type"><select value={e.question_type} onChange={(ev) => setEdit({ ...e, question_type: ev.target.value })}>{[...QTYPES, "diagram"].map((t) => <option key={t}>{t}</option>)}</select></Field>
            <Field label="Difficulty"><select value={e.difficulty || ""} onChange={(ev) => setEdit({ ...e, difficulty: ev.target.value || null })}><option value="">unrated</option><option>easy</option><option>medium</option><option>hard</option></select></Field>
            <Field label="Subject"><input value={e.subject || ""} onChange={(ev) => setEdit({ ...e, subject: ev.target.value })} /></Field>
            <Field label="Topic"><input value={e.topic || ""} onChange={(ev) => setEdit({ ...e, topic: ev.target.value })} /></Field>
            <Field label="Level"><input value={e.level || ""} onChange={(ev) => setEdit({ ...e, level: ev.target.value })} /></Field>
          </div>
          <label className="check"><input type="checkbox" checked={e.auto_scorable} onChange={(ev) => setEdit({ ...e, auto_scorable: ev.target.checked })} /> Suitable for automatic scoring (untick if it depends on a figure the model cannot see)</label>
          <Field label="Learning objective" hint={q.objective_verified ? "verified" : "unverified: not checked against a syllabus"}><input value={e.learning_objective || ""} onChange={(ev) => setEdit({ ...e, learning_objective: ev.target.value })} /></Field>
          <button className="btn" disabled={!edit || busy} onClick={() => run(() => api.patch(`/api/questions/${id}`, edit), "Question updated").then(() => (setEdit(null), reload()))}>Save question edits</button>

          <h3>Reference answer & rubric {a0 && <span className="muted small" style={{ textTransform: "none" }}>v{a0.version} · {a0.source}{a0.generated_by ? ` · ${a0.generated_by}` : ""}{a0.is_official ? " · OFFICIAL SCHEME" : " · not an official marking scheme"}</span>}</h3>
          {answerForm && (
            <>
              <Field label="Reference answer"><textarea value={answerForm.reference_answer} onChange={(ev) => setAns({ ...answerForm, reference_answer: ev.target.value })} /></Field>
              <div className="grid3">
                {q.question_type === "multiple_choice" && <Field label="Correct option"><input value={answerForm.correct_option} onChange={(ev) => setAns({ ...answerForm, correct_option: ev.target.value.toUpperCase() })} /></Field>}
                <Field label="Numeric answer" hint="enables deterministic marking"><input value={answerForm.numeric_answer} onChange={(ev) => setAns({ ...answerForm, numeric_answer: ev.target.value })} /></Field>
                <Field label="Unit"><input value={answerForm.unit} onChange={(ev) => setAns({ ...answerForm, unit: ev.target.value })} /></Field>
              </div>
              <Field label="Working"><textarea value={answerForm.working} onChange={(ev) => setAns({ ...answerForm, working: ev.target.value })} /></Field>
              <Field label="Rubric mode"><select value={answerForm.rubric_mode} onChange={(ev) => setAns({ ...answerForm, rubric_mode: ev.target.value })}><option value="all">all — criteria sum to the marks</option><option value="pool">pool — any creditable points, capped at the marks</option></select></Field>
              <Field label="Rubric criteria (one per line: marks | description)"><textarea style={{ minHeight: 110 }} value={answerForm.rubric} onChange={(ev) => setAns({ ...answerForm, rubric: ev.target.value })} /></Field>
              <div className="grid2">
                <Field label="Acceptable alternatives (one per line)"><textarea value={answerForm.acceptable_alternatives} onChange={(ev) => setAns({ ...answerForm, acceptable_alternatives: ev.target.value })} /></Field>
                <Field label="Common misconceptions (one per line)"><textarea value={answerForm.common_misconceptions} onChange={(ev) => setAns({ ...answerForm, common_misconceptions: ev.target.value })} /></Field>
              </div>
              <button className="btn" disabled={!ans || busy} onClick={saveAnswer}>Save answer & rubric</button>
            </>
          )}
        </div>
        <div>
          <h3>Source</h3>
          {q.source_document ? (
            <div className="small" style={{ marginBottom: 6 }}>
              {q.source_document.filename} · pages {q.source_pages?.join(", ")} · <a href={`/api/documents/${q.source_document.id}/file`} target="_blank" rel="noreferrer">open original</a>
              {q.source_passage && q.origin === "exam_extracted" && <div className="muted">{q.source_passage}</div>}
            </div>
          ) : <div className="muted small">Manual question</div>}
          {q.origin === "textbook_generated" && q.source_passage && <><div className="small muted">Passage given to the generator:</div><pre className="text" style={{ maxHeight: 220 }}>{q.source_passage}</pre></>}
          {q.source_page_texts?.map((p: any) => <div key={p.page_number} style={{ marginTop: 8 }}><div className="small muted">Extracted text, page {p.page_number}</div><pre className="text" style={{ maxHeight: 300 }}>{p.text}</pre></div>)}
          <h3>Review history</h3>
          {q.reviews.length ? q.reviews.map((r: any) => <div key={r.id} className="small">{fmt.date(r.created_at)} · <b>{r.decision}</b> {r.comment && `— ${r.comment}`}</div>) : <div className="muted small">None yet</div>}
          <div className="small muted" style={{ marginTop: 6 }}>Generated by: {q.generated_by || "—"} · revision {q.revision}{q.prompt_version ? ` · prompt ${q.prompt_version}` : ""}{q.generation_batch_id ? ` · batch ${q.generation_batch_id}` : ""}</div>
          {q.source_document?.permission_status && <div className="small muted">Source permission: {q.source_document.permission_status}{q.source_permission ? ` — ${q.source_permission.reason || ""}` : ""}</div>}
          {(q.exam_board || q.exam_session || q.paper_number) && <div className="small muted">{[q.exam_board, q.exam_session, q.paper_number && `Paper ${q.paper_number}`, q.subquestion_number && `part ${q.subquestion_number}`].filter(Boolean).join(" · ")}</div>}
          <h3>Independent verification</h3>
          {q.verifications?.length ? q.verifications.map((v: any) => (
            <div key={v.id} className="small" style={{ marginBottom: 4 }}>
              <Badge v={v.verdict} tone={v.verdict === "agree" ? "ok" : v.verdict === "disagree" ? "bad" : "warn"} /> {v.verifier_model} {v.independent ? "(different model)" : <b>(same model: not independent)</b>}
              {v.disagreements?.length > 0 && <div className="muted">{v.disagreements.join(" · ")}</div>}
            </div>
          )) : <div className="muted small">Not verified. Agreement between models is not proof of correctness; a human decides.</div>}
        </div>
      </div>
    </Modal>
  );
}

function ImportQuestions({ onDone }: { onDone: () => void }) {
  const [text, setText] = useState("");
  const [by, setBy] = useState("");
  const [doc, setDoc] = useState("");
  const [result, setResult] = useState<any>(null);
  const { data: docs } = useLoad(() => api.get("/api/documents"));
  const { busy, run } = useAction();
  const parse = (): any[] => {
    const s = text.trim();
    if (!s) return [];
    if (s.startsWith("[")) return JSON.parse(s);
    if (s.startsWith("{") && s.includes("\"questions\"") && !s.includes("\n{")) return JSON.parse(s).questions;
    return s.split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l));
  };
  return (
    <Panel title="Import questions and answers">
      <div className="note small">Paste or load a JSON array, a {"{"}"questions": [...]{"}"} object, or JSONL (one question per line). An exported file can be re-imported here. Each item needs <code>question_text</code>, <code>marks</code>, <code>reference_answer</code> and a <code>rubric</code> list of {"{"}"description", "marks"{"}"}. Optional fields: <code>question_type</code>, <code>options</code>/<code>correct_option</code>, <code>difficulty</code>, <code>topic</code>, <code>subject</code>, <code>form</code>, <code>source_document</code> (filename or id), <code>source_pages</code>. Imported questions are drafts awaiting review: they are never approved automatically. Duplicates, questions that copy the source text, and sources without permission are skipped.</div>
      <div className="grid2">
        <Field label="Written by (recorded on every question)"><input value={by} onChange={(e) => setBy(e.target.value)} placeholder="e.g. Mr Moyo, or Claude Opus 5.5 (Claude Code session)" /></Field>
        <Field label="Default source document (optional)">
          <select value={doc} onChange={(e) => setDoc(e.target.value)}>
            <option value="">None / per item</option>
            {docs?.map((d: any) => <option key={d.id} value={d.id}>{d.filename}</option>)}
          </select>
        </Field>
      </div>
      <Field label="Load file"><input type="file" accept=".json,.jsonl,.txt" onChange={async (e) => { const f = e.target.files?.[0]; if (f) setText(await f.text()); }} /></Field>
      <Field label="Questions JSON"><textarea style={{ minHeight: 200, fontFamily: "monospace" }} value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <button className="btn primary" disabled={!text.trim() || by.trim().length < 3 || busy} onClick={() => run(async () => {
        const items = parse();
        if (!items.length) throw new Error("No questions found in the text");
        setResult(await api.post("/api/questions/import-json", { items, generated_by: by.trim(), default_document: doc || null }));
      })}>Import as drafts</button>
      {result && (
        <div className="note small" style={{ marginTop: 10 }}>
          Imported {result.created} question(s) for review; {result.skipped.length} skipped.
          {result.skipped.slice(0, 10).map((x: any) => <div key={x.item}>item {x.item + 1}: {x.reason}</div>)}
          {result.created > 0 && <div><button className="btn small" onClick={onDone}>Go to review</button></div>}
        </div>
      )}
    </Panel>
  );
}
