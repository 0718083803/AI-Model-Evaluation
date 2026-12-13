import { useState } from "react";
import { api, qs } from "../api";
import { Badge, Empty, Loading, PageHead, Panel, fmt, useAction, useLoad, useToast } from "../components/ui";
import { useActiveWorkspaceId } from "../workspace";

export default function HumanReview() {
  const ws = useActiveWorkspaceId();
  const { data, error, reload } = useLoad(() => api.get(`/api/human-review${qs({ workspace_id: ws, limit: 200 })}`), [ws]);
  const [sel, setSel] = useState<any>(null);
  const [mark, setMark] = useState({ score: "", comment: "", reviewer: "", calibration: false, status: "accepted" });
  const { busy, run } = useAction();
  const toast = useToast();
  const detail = useLoad(
    () => (sel ? (sel.kind === "dataset"
      ? api.get(`/api/generic-responses/${sel.response_id}${qs({ workspace_id: ws })}`)
      : api.get(`/api/responses/${sel.response_id}`)) : Promise.resolve(null)),
    [sel?.response_id, ws],
  );

  const pick = (item: any) => {
    setSel(item);
    setMark({ score: item.max_score ? String(item.score ?? "") : "", comment: "", reviewer: "", calibration: false, status: "accepted" });
  };

  const saveMark = () => {
    if (!sel || mark.score === "") return;
    const body = { score: Number(mark.score), comment: mark.comment || null, reviewer: mark.reviewer || null, calibration: mark.calibration };
    const url = sel.kind === "dataset"
      ? `/api/generic-responses/${sel.response_id}/human-mark${qs({ workspace_id: ws })}`
      : `/api/responses/${sel.response_id}/human-mark`;
    run(() => api.post(url, body), mark.calibration ? "Calibration mark saved" : "Human mark saved (it now takes precedence)").then(() => (reload(), detail.reload()));
  };

  const saveReview = () => {
    if (!sel) return;
    const url = sel.kind === "dataset"
      ? `/api/generic-responses/${sel.response_id}/review${qs({ workspace_id: ws })}`
      : `/api/responses/${sel.response_id}/review`;
    run(() => api.post(url, { status: mark.status, comment: mark.comment || null }), "Review status saved").then(() => (reload(), detail.reload()));
  };

  const saveMarkAndReview = () => {
    if (!sel || mark.score === "") return;
    if (sel.kind !== "dataset") {
      toast("Combined mark + review is available for dataset experiments only; save the mark and status separately here.", true);
      return;
    }
    const url = `/api/generic-responses/${sel.response_id}/review${qs({ workspace_id: ws })}`;
    run(() => api.post(url, {
      status: mark.status, comment: mark.comment || null, score: Number(mark.score),
      reviewer: mark.reviewer || null, calibration: mark.calibration,
    }), "Human mark and review status saved together").then(() => (reload(), detail.reload()));
  };

  const d = detail.data;
  const maxMarks = d?.experiment?.evaluation?.max_score ?? d?.question?.marks ?? d?.evaluations?.[0]?.max_score ?? 1;

  return (
    <>
      <PageHead
        title="Human Review"
        desc="Human scores are stored as separate evaluation evidence and take precedence over the automatic evaluator. Review status never changes the model's score by itself. In blind experiments identities stay hidden until an audited reveal in the experiment view."
      />
      <div className="split">
        <Panel tight title={`Awaiting review (${data?.items?.length ?? 0})`}>
          {!data ? <Loading error={error} /> : !data.items.length ? <Empty title="Nothing waiting for review">Responses with accepted or rejected status leave this queue.</Empty> : (
            <table className="t">
              <thead><tr><th>Experiment</th><th>Model</th><th>Outcome</th><th className="num">Score</th><th>Status</th><th>Received</th><th /></tr></thead>
              <tbody>
                {data.items.map((r: any) => (
                  <tr key={r.response_id} className={sel?.response_id === r.response_id ? "sel" : ""}>
                    <td><b>{r.experiment_name}</b><div className="small muted">{r.kind}</div></td>
                    <td className="small">{r.identity_hidden ? `${r.blind_label} (hidden)` : r.model}</td>
                    <td><Badge v={r.outcome} /></td>
                    <td className="num">{r.max_score ? `${fmt.n(r.score)}/${fmt.n(r.max_score)}` : "—"}</td>
                    <td><Badge v={r.review_status} /></td>
                    <td className="small">{fmt.date(r.created_at)}</td>
                    <td><button className="btn small" onClick={() => pick(r)}>Review</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <div className="note" style={{ margin: 10 }}>{data?.note}</div>
        </Panel>

        <Panel title={sel ? `Mark response ${sel.response_id}` : "Response detail"}>
          {!sel ? <Empty title="Select a response" /> : !d ? <Loading error={detail.error} /> : (
            <>
              <div className="note">
                {sel.identity_hidden ? `${sel.blind_label} — identity hidden` : (d.model?.name || d.response?.model || sel.model)}
                {" · "}{d.experiment?.task_type || d.question?.question_type || "task"}
                {" · "}maximum {fmt.n(maxMarks)} marks
              </div>
              <h3>Input</h3>
              <pre className="text">{d.record ? JSON.stringify(d.record.input, null, 2) : JSON.stringify(d.question || {}, null, 2)}</pre>
              <h3>Reference</h3>
              <pre className="text">{d.record ? JSON.stringify(d.record.reference, null, 2) : JSON.stringify(d.question?.answer || {}, null, 2)}</pre>
              <h3>Model output</h3>
              <pre className="text">{d.response?.response_text ?? "(empty or unavailable)"}</pre>
              <h3>Evaluations</h3>
              {(d.evaluations || []).map((ev: any) => (
                <div key={ev.id} className="note" style={{ marginBottom: 6 }}>
                  <b>{ev.role} · {ev.method}</b> — {ev.outcome} · {fmt.n(ev.score)}/{fmt.n(ev.max_score)}
                  <div className="small">{ev.explanation}</div>
                </div>
              ))}
              <h3>Human mark</h3>
              <div className="grid2">
                <label className="f"><span>Score (0–{fmt.n(maxMarks)})</span><input type="number" min={0} max={maxMarks} step="any" value={mark.score} onChange={(e) => setMark({ ...mark, score: e.target.value })} /></label>
                <label className="f"><span>Reviewer</span><input value={mark.reviewer} onChange={(e) => setMark({ ...mark, reviewer: e.target.value })} placeholder="local-user" /></label>
              </div>
              <label className="f"><span>Comment</span><textarea value={mark.comment} onChange={(e) => setMark({ ...mark, comment: e.target.value })} /></label>
              <div className="check"><input type="checkbox" checked={mark.calibration} onChange={(e) => setMark({ ...mark, calibration: e.target.checked })} /><span>Calibration only (does not override the score)</span></div>
              <div className="row">
                <button className="btn" disabled={busy || mark.score === ""} onClick={saveMark}>Save human score only</button>
                {sel.kind === "dataset" && (
                  <button className="btn primary" disabled={busy || mark.score === ""} onClick={saveMarkAndReview}>Save mark + review status</button>
                )}
              </div>
              <div className="small muted" style={{ marginTop: 6 }}>
                A score saved on its own leaves the item pending until you save a status; the combined button applies both or neither.
              </div>
              <h3>Review status</h3>
              <div className="row">
                <select value={mark.status} onChange={(e) => setMark({ ...mark, status: e.target.value })} style={{ width: 180 }}>
                  {["accepted", "rejected", "needs_correction", "pending"].map((s) => <option key={s}>{s}</option>)}
                </select>
                <button className="btn" disabled={busy} onClick={saveReview}>Save status</button>
              </div>
              <div className="small muted" style={{ marginTop: 8 }}>Review status is stored on the response; the human score is a separate evaluation record with its own reviewer and timestamp.</div>
            </>
          )}
        </Panel>
      </div>
    </>
  );
}
