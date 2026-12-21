import { useEffect, useState } from "react";
import { api, type Proposal, type Question, type Workspace } from "../lib/api";
import { marks } from "../lib/format";

const VERDICT: Record<string, { text: string; cls: string }> = {
  evidenced: { text: "suggests award", cls: "text-emerald-700" },
  not_evidenced: { text: "suggests no award", cls: "text-rose-700" },
  refer: { text: "no suggestion — teacher decides", cls: "text-slate-500" },
};

// Machine (M12) step suggestions. Shown only when the administrator enabled AI suggestions for this exam; otherwise
// the server refuses them and this panel says so. Suggestions never change marks: accepting one records the
// teacher's own decision for that step, which the teacher can change at any time.
export default function MachineSuggestions({ ws, question, canAi = false, canAccept = false, onAccept }: {
  ws: Workspace; question: Question; canAi?: boolean; canAccept?: boolean;
  onAccept?: (optionId: string, stepId: string, decision: "award" | "no_award") => void;
}) {
  const visible = ws.machine_marks.startsWith("visible");
  const [items, setItems] = useState<Proposal[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const runAi = async () => {
    setBusy(true); setErr(null);
    try { setItems(await api.aiEvaluate(ws.booklet.id)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => {
    if (!visible) { setItems(null); return; }
    api.proposals(ws.booklet.id).then(setItems).catch((e) => setErr(e.message));
  }, [visible, ws]);

  if (!visible) {
    return (
      <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-3 text-xs text-slate-600">
        <b>AI-suggested marks:</b> not enabled for this examination (administrator setting). Evaluate manually; nothing is lost.
      </div>
    );
  }
  const mine = (items ?? []).filter((p) => p.question_id === question.id);
  const step = (oid: string | undefined, sid: string) => question.options.find((o) => o.id === oid)?.steps.find((s) => s.id === sid);
  return (
    <div className="rounded-lg border border-violet-300 bg-violet-50 p-3 text-xs text-violet-950" data-testid="machine-suggestions">
      <div className="mb-1 flex items-center justify-between gap-2">
        <p><b>AI-suggested marks</b> — a second opinion only. Your decision is the mark.</p>
        {canAi && <button className="rounded border border-violet-400 bg-white px-2 py-0.5 text-violet-900 hover:bg-violet-100 disabled:opacity-50" disabled={busy} onClick={runAi}>{busy ? "Running…" : "Run AI evaluation"}</button>}
      </div>
      {err && <p className="text-rose-700">{err}</p>}
      {items && mine.length === 0 && (
        <p className="text-violet-800">No suggestions for {question.id}. They are made only after you confirm a transcription, and only for scheme steps with an “Auto-check value”.</p>
      )}
      <ul className="space-y-1">
        {mine.map((p) => {
          const v = VERDICT[p.proposal] ?? { text: p.proposal, cls: "" };
          const s = step(p.detail?.option_id, p.item_id);
          return (
            <li key={`${p.item_id}-${p.timestamp}`} className="rounded bg-white/70 px-2 py-1">
              <span className="font-mono">{p.item_id}</span> {s?.description ?? ""} · <span className={`font-semibold ${v.cls}`}>{v.text}</span>
              {p.proposal === "evidenced" && <> · {marks(tickMarks(p.proposed_ticks, ws.scheme.tick))}</>}
              {p.detail?.reason && <span className="block text-violet-800">Why: {p.detail.reason}{p.detail.line ? ` (line: “${p.detail.line}”)` : ""}</span>}
              <span className="block text-[10px] text-violet-600">{p.model_version}</span>
              {canAccept && onAccept && s && (p.proposal === "evidenced" || p.proposal === "not_evidenced") && (
                <button className="mt-0.5 rounded border border-violet-400 bg-white px-1.5 text-[11px] text-violet-900 hover:bg-violet-100"
                  onClick={() => onAccept(p.detail?.option_id ?? question.options[0].id, p.item_id, p.proposal === "evidenced" ? "award" : "no_award")}>
                  Accept suggestion as my decision</button>)}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function tickMarks(ticks: number, tick: string): string {
  const [a, b] = tick.split("/");
  return b ? `${ticks * Number(a)}/${b}` : String(ticks * Number(a));
}
