import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type Decision, type MachineItem, type MachineReview, type PageImageRef } from "../lib/api";
import { can, useAuth } from "../lib/auth";
import { marks } from "../lib/format";
import Snippet from "../components/Snippet";
import { Button, Card, Chip, ErrorBanner, Notice, inputCls } from "../components/ui";

// Teacher snippet review: only the steps the machine was unsure about are shown; confident steps are listed and
// accepted with one click; the teacher then finalises. Every mark recorded here is the teacher's own decision.
export default function ReviewPage() {
  const id = Number(useParams().id);
  const { user } = useAuth();
  const nav = useNavigate();
  const [mr, setMr] = useState<MachineReview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [polls, setPolls] = useState(0);              // a failed check is retried instead of stopping
  const latest = useRef(0);                           // drops a reply that a later load or action overtook
  const load = useCallback(() => {
    const n = ++latest.current;
    return api.machineReview(id).then((r) => { if (n === latest.current) setMr(r); })
      .catch((e) => { if (n === latest.current) setError(e.message); }).finally(() => setPolls((p) => p + 1));
  }, [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {                                   // follow a booklet that is being read
    if (!mr?.reading || busy) return;
    const t = setTimeout(load, 2000);
    return () => clearTimeout(t);
  }, [mr, polls, busy, load]);
  const run = async (f: () => Promise<MachineReview>) => {
    setBusy(true); setError(null); latest.current++;
    try { setMr(await f()); } catch (e) { setError((e as Error).message); await load(); } finally { setBusy(false); }
  };
  const finalise = async () => {
    if (!confirm("Finalise this student's evaluation? The server recalculates the total; the administrator then publishes it.")) return;
    setError(null);
    try { const r = await api.result(id); await api.signoff(id, r); nav(`/booklets/${id}/report`); }
    catch (e) { setError((e as Error).message); }
  };

  if (!mr) return <div className="space-y-2"><Link to="/" className="text-sm text-indigo-700">← Dashboard</Link><ErrorBanner error={error} /></div>;
  const canMark = can(user, "mark");
  const doubtful = mr.items.filter((i) => i.needs_teacher && i.status === "open");
  const confident = mr.items.filter((i) => !i.needs_teacher && i.status === "open");
  const decided = mr.items.filter((i) => i.status !== "open");
  const shown = new Map<string, PageImageRef>();      // the page images behind "Accept all"
  for (const i of confident) {
    if (i.page_no && i.revision && i.view_sha) shown.set(`${i.page_no}.${i.revision}`, { page_no: i.page_no, revision: i.revision, view_sha: i.view_sha });
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/" className="text-sm text-indigo-700">← Dashboard</Link>
        <h1 className="text-xl font-semibold">Quick review <span className="font-mono">{mr.booklet_id}</span></h1>
        {mr.roll_number && <span className="text-sm">Roll no. <b>{mr.roll_number}</b></span>}
        <span className="text-sm text-slate-600">Machine draft: <b>{marks(mr.machine_draft_total)}</b> / {marks(mr.max_total ?? "")} (not a mark)</span>
        <div className="ml-auto flex gap-2">
          {can(user, "initiate_ai") && <Button tone="secondary" disabled={busy || mr.reading} onClick={() => run(() => api.autoScore(id))}>Score again</Button>}
          <Link to={`/booklets/${id}/mark`}><Button tone="secondary">Full evaluation screen</Button></Link>
        </div>
      </div>
      <ErrorBanner error={error} onClose={() => setError(null)} />
      {!mr.released && <Notice tone="warn">The scanner has not sent this answer sheet yet. You can look, but decisions open once the page checks are complete.</Notice>}
      {mr.stale && <Notice tone="warn">The scheme changed after scoring. Use “Score again”.</Notice>}
      {mr.reading && <Notice>Pages are being read. New drafts will appear here when that is done.</Notice>}
      {!mr.reading && mr.items.length === 0 && <Notice>No machine scores yet (pages still processing, no active scheme, or nothing readable). Use “Score again”, or evaluate in the full screen.</Notice>}
      <div className="grid grid-cols-3 gap-3 text-center">
        <Stat label="Need your check" value={doubtful.length} tone="text-amber-700" />
        <Stat label="Machine confident" value={confident.length} tone="text-emerald-700" />
        <Stat label="Decided by you" value={decided.length} tone="text-indigo-700" />
      </div>
      <p className="text-xs text-slate-500">{mr.note} Steps below {Math.round(mr.threshold * 100)}% confidence, every “no award”, OR questions and answers not found always come to you.</p>

      <Card title={`Needs your check (${doubtful.length})`}>
        {doubtful.length === 0 ? <p className="text-sm text-slate-500">Nothing left to check here.</p> : (
          <ul className="space-y-4">{doubtful.map((i) => <ItemCard key={`${i.id} ${i.question_id} ${i.option_id} ${i.step_id} ${i.view_sha}`} item={i} disabled={!canMark || busy || !mr.released} onDecide={(d, r) => run(() => api.machineDecide(i.id, d, r, i.view_sha ?? undefined))} />)}</ul>
        )}
      </Card>

      <Card title={`Machine confident (${confident.length})`} actions={canMark && confident.length > 0 &&
        <Button tone="success" disabled={busy || !mr.released} onClick={() => run(() => api.approveConfident(id, [...shown.values()]))}>Accept all {confident.length} as my decisions</Button>}>
        {confident.length === 0 ? <p className="text-sm text-slate-500">None open.</p> : (
          <table className="w-full text-sm"><tbody>{confident.map((i) => (
            <tr key={i.id} className="border-t border-slate-100">
              <td className="py-1 font-mono">{i.question_id}·{i.step_id}</td><td>{i.description}</td>
              <td>award {marks(i.marks)}</td><td className="text-xs text-slate-500">{Math.round(i.confidence * 100)}% · read “{i.line}”</td>
            </tr>))}</tbody></table>)}
      </Card>

      {decided.length > 0 && (
        <details className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
          <summary className="cursor-pointer font-semibold">Your decisions ({decided.length})</summary>
          <ul className="mt-2 space-y-1">{decided.map((i) => <li key={i.id}><span className="font-mono">{i.question_id}·{i.step_id}</span> {i.status === "accepted" ? "accepted the machine’s" : "changed the machine’s"} “{i.suggestion}” · {i.decided_by}</li>)}</ul>
        </details>
      )}

      {canMark && <div className="flex items-center gap-3 rounded-lg border border-indigo-200 bg-indigo-50 p-3">
        <span className="text-sm text-indigo-900">When every question is resolved, finalise. Questions the machine could not find (e.g. not attempted) are handled in the full evaluation screen.</span>
        <Button className="ml-auto" disabled={doubtful.length > 0 || confident.length > 0} onClick={finalise}>Finalise & submit</Button>
      </div>}
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone: string }) {
  return <div className="rounded-lg border border-slate-200 bg-white p-3"><div className={`text-2xl font-semibold ${tone}`}>{value}</div><div className="text-xs text-slate-500">{label}</div></div>;
}

function ItemCard({ item: i, disabled, onDecide }: { item: MachineItem; disabled: boolean; onDecide: (d: Decision, reason?: string) => void }) {
  const [holding, setHolding] = useState(false);
  const [reason, setReason] = useState("");
  const sug = i.suggestion === "award" ? `award ${marks(i.marks)}` : i.suggestion === "no_award" ? "no award" : "no suggestion";
  return (
    <li className="grid grid-cols-1 gap-3 rounded-lg border border-amber-200 bg-amber-50/40 p-3 lg:grid-cols-[3fr_2fr]">
      <div>
        {i.view_sha && i.box ? <Snippet sha={i.view_sha} box={i.box} />
          : <p className="rounded border border-dashed border-slate-300 p-4 text-sm text-slate-500">No snippet: the machine did not find this answer. Use the full evaluation screen.</p>}
        {i.page_no && <p className="mt-1 text-xs text-slate-500">Page {i.page_no} (rev {i.revision})</p>}
      </div>
      <div className="text-sm">
        <p className="font-semibold">{i.question_id}{i.option_id !== "A" ? ` option ${i.option_id}` : ""} · step {i.step_id} <span className="font-normal text-slate-500">({marks(i.max_marks)} mark)</span></p>
        <p className="text-slate-700">{i.description}</p>
        <p className="mt-2"><Chip className="bg-violet-100 text-violet-800">machine: {sug} · {Math.round(i.confidence * 100)}%</Chip></p>
        <p className="mt-1 text-xs text-slate-600">Why: {i.reason}</p>
        {i.line && <p className="text-xs text-slate-600">Read as: <span className="font-mono">{i.line}</span></p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <Button tone="success" disabled={disabled || !i.box} onClick={() => onDecide("award")}>✓ Award</Button>
          <Button tone="danger" disabled={disabled || !i.box} onClick={() => onDecide("no_award")}>✗ No award</Button>
          <Button tone="secondary" disabled={disabled || !i.box} onClick={() => setHolding(true)}>Hold</Button>
        </div>
        {holding && <div className="mt-2 flex gap-2">
          <input className={inputCls} placeholder="Why is it held?" value={reason} onChange={(e) => setReason(e.target.value)} />
          <Button tone="secondary" disabled={reason.trim().length < 3} onClick={() => { onDecide("hold", reason); setHolding(false); }}>Hold</Button>
        </div>}
      </div>
    </li>
  );
}
