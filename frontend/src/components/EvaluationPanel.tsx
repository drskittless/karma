import { useState } from "react";
import { api, type Decision, type Mark, type Question, type Region, type Workspace } from "../lib/api";
import { DECISION_LABEL, questionMarkText, STATE_LABEL, STATE_STYLE, stepMarks } from "../lib/format";
import { Button, Chip, Notice, inputCls } from "./ui";
import MachineSuggestions from "./MachineSuggestions";

type Act = (f: () => Promise<Workspace>) => Promise<void>;

export function StepRow({ step, tick, mark, invalidated, disabled, onDecide }: {
  step: Question["options"][number]["steps"][number]; tick: string; mark?: Mark; invalidated: boolean; disabled: boolean;
  onDecide: (d: Decision, reason?: string) => void;
}) {
  const [holding, setHolding] = useState(false);
  const [reason, setReason] = useState("");
  const cur = mark?.decision;
  const btn = (d: Decision, label: string, active: string) => (
    <button disabled={disabled} onClick={() => (d === "hold" ? setHolding(true) : onDecide(d))} aria-pressed={cur === d}
      className={`rounded border px-2 py-1 text-xs font-medium disabled:opacity-50 ${cur === d ? active : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"}`}>{label}</button>
  );
  return (
    <li className="rounded-md border border-slate-200 p-2">
      <div className="flex items-start justify-between gap-2">
        <div className="text-sm">
          <span className="font-mono text-xs text-slate-500">{step.id}</span> {step.description}
          <span className="ml-1 text-xs text-slate-500">({stepMarks(step, tick)} mark{step.prerequisites.length ? `; needs ${step.prerequisites.join(", ")}` : ""}{step.carry_forward ? "; ECF allowed" : ""})</span>
        </div>
        <div className="flex shrink-0 gap-1">
          {btn("award", "✓ Award", "border-emerald-600 bg-emerald-600 text-white")}
          {btn("no_award", "✗ No award", "border-rose-600 bg-rose-600 text-white")}
          {btn("hold", "Hold", "border-amber-500 bg-amber-500 text-white")}
        </div>
      </div>
      {mark && <p className="mt-1 text-xs text-slate-500">{DECISION_LABEL[mark.decision]} by {mark.examiner}{mark.reason ? ` — ${mark.reason}` : ""}</p>}
      {invalidated && !mark && <p className="mt-1 text-xs text-rose-700">Earlier decision was invalidated by a rescan — decide again on the new scan.</p>}
      {holding && !disabled && (
        <div className="mt-2 flex gap-2">
          <input className={inputCls} placeholder="Why is this held? (e.g. digit obscured)" value={reason} onChange={(e) => setReason(e.target.value)} />
          <Button tone="secondary" disabled={reason.trim().length < 3} onClick={() => { onDecide("hold", reason); setHolding(false); setReason(""); }}>Hold</Button>
          <Button tone="ghost" onClick={() => setHolding(false)}>Cancel</Button>
        </div>
      )}
    </li>
  );
}

// Unconfirmed transcription of a region, and the confirmed text it was typed over.
export type Drafts = Map<number, { text: string; base: string }>;

export function RegionCard({ region, onAct, canRead, drafts }: { region: Region; onAct: Act; canRead: boolean; drafts?: Drafts }) {
  const confirmed = region.transcription ?? "";
  const [text, setLocalText] = useState(() => {
    const draft = drafts?.get(region.id);
    if (draft?.text === confirmed) drafts?.delete(region.id);
    return draft?.text ?? confirmed;
  });
  const [base, setBase] = useState(() => drafts?.get(region.id)?.base ?? confirmed);
  const setText = (value: string) => {
    if (value === confirmed) { drafts?.delete(region.id); setBase(confirmed); }
    else drafts?.set(region.id, { text: value, base });
    setLocalText(value);
  };
  const [raw, setRaw] = useState<{ text: string; confidence: number | null; model: string; latex?: string } | null>(region.machine_reading);
  const [showLatex, setShowLatex] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const read = async () => {
    setBusy(true); setErr(null);
    try { const r = await api.machineReading(region.id); setRaw(r); }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <div className={`rounded-md border p-2 text-sm ${region.stale ? "border-rose-300 bg-rose-50" : "border-slate-200"}`}>
      <div className="mb-1 flex items-center justify-between text-xs text-slate-500">
        <span>Region #{region.id} · page {region.page_no} rev {region.revision} · option {region.option_id}{region.stale ? " · OLD SCAN — redraw on the new page" : ""}</span>
        <button className="text-rose-600 hover:underline" onClick={() => { const r = prompt("Reason for removing this region?"); if (r && r.length >= 3) onAct(() => api.removeRegion(region.id, r)); }}>remove</button>
      </div>
      <label className="block text-xs font-medium text-slate-600">What the student wrote (teacher-confirmed text — correct the recognised text here)</label>
      <textarea className={`${inputCls} mt-1 font-mono`} rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="Type exactly what is written. Do not correct the student's work." />
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <Button tone="secondary" disabled={text === (region.transcription ?? "")} onClick={() => onAct(async () => {
          const saved = await api.transcribe(region.id, text);
          if (drafts?.get(region.id)?.text === text) drafts.delete(region.id);
          return saved;
        })}>Confirm transcription</Button>
        {canRead && <Button tone="ghost" disabled={busy || region.stale} onClick={read}>{busy ? "Reading…" : "Machine-read handwriting"}</Button>}
        {region.transcription !== null && <Chip className="bg-emerald-100 text-emerald-800">confirmed</Chip>}
      </div>
      {base !== confirmed && (
        <p role="status" className="mt-1 text-xs text-amber-800">
          The confirmed text changed while you were typing. It is now “{confirmed}”. <button className="underline" onClick={() => setText(confirmed)}>Use the confirmed text</button>
        </p>
      )}
      {err && <p className="mt-1 text-xs text-rose-700">{err}</p>}
      {raw && (
        <div className="mt-2 rounded border border-amber-200 bg-amber-50 p-2 text-xs">
          <div className="mb-1 font-medium text-amber-900">Unconfirmed machine reading ({raw.model}{raw.confidence !== null ? `, model confidence ${(raw.confidence * 100).toFixed(0)}%` : ""}) — check every character against the ink</div>
          <pre className="whitespace-pre-wrap font-mono text-slate-800">{(showLatex && raw.latex ? raw.latex : raw.text) || "(nothing read)"}</pre>
          {raw.latex && <label className="mt-1 flex items-center gap-1 text-slate-600"><input type="checkbox" checked={showLatex} onChange={(e) => setShowLatex(e.target.checked)} />Show the raw LaTeX the reader wrote</label>}
          <Button tone="ghost" className="mt-1" onClick={() => setText(raw.text)}>Copy into transcription to check and correct</Button>
        </div>
      )}
    </div>
  );
}

export default function EvaluationPanel({ ws, question, canMark, canAdjudicate, canRead, canAi = false, onAct, onSignoff, drafts }: {
  ws: Workspace; question: Question; canMark: boolean; canAdjudicate: boolean; canRead: boolean; canAi?: boolean; onAct: Act; onSignoff: () => void; drafts?: Drafts;
}) {
  const id = ws.booklet.id;
  const q = question;
  const r = ws.result.questions[q.id];
  const rev = ws.revisions[q.id];
  const attempted = ws.attempted[q.id] ?? [];
  const optionId = r.option_id ?? attempted[0] ?? q.options[0].id;
  const option = q.options.find((o) => o.id === optionId) ?? q.options[0];
  const regions = ws.regions.filter((x) => x.question_id === q.id && !x.removed);
  const hasRegion = regions.some((x) => x.option_id === option.id && !x.stale);
  const markOf = (sid: string) => ws.marks.find((m) => m.question_id === q.id && m.option_id === option.id && m.step_id === sid);
  const wasInvalidated = (sid: string) => ws.invalidated.some((m) => m.question_id === q.id && m.step_id === sid);
  const unresolved = ws.result.unresolved.length;
  // D39: 'answer any k of n' parts; extra attempts are ruled out by the teacher, never automatically
  const notCounted = ws.not_counted ?? {};
  const groupParts = q.group ? ws.scheme.questions.filter((x) => x.group === q.group) : [];
  const counted = groupParts.filter((x) => ws.result.questions[x.id]?.state === "marked").length;
  const overLimit = !!q.group && !!q.pick && counted > q.pick;

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="rounded-lg border border-slate-200 bg-white p-3">
        <div className="flex items-center justify-between">
          <h3 className="font-semibold">{q.id} <span className="font-normal text-slate-500">{q.title}</span></h3>
          <Chip className={STATE_STYLE[r.state]}>{STATE_LABEL[r.state]}</Chip>
        </div>
        <p className="mt-1 text-2xl font-semibold text-slate-900">{questionMarkText(r.state, r.marks, r.max_marks)}</p>
        {r.notes.length > 0 && <ul className="mt-1 list-disc pl-4 text-xs text-slate-600">{r.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
        <p className="text-xs text-slate-500">Maximum {r.max_marks} · AI-suggested marks appear below only when the administrator enabled them</p>
        {r.excluded_options.length > 0 && <p className="text-xs text-slate-500">Not marked: option {r.excluded_options.join(", ")} ({ws.adjudicated[q.id] ? "teacher's ruling" : "choice rule"})</p>}
      </div>

      {q.options.length > 1 && <Notice>OR question — attempted: {attempted.length ? attempted.join(", ") : "none yet"}. If more than one option is attempted, rule which option is marked (with the instruction applied); Rubrica never picks the higher score.</Notice>}

      {!hasRegion && canMark && <Notice tone="warn">Draw the answer region for {q.id}{q.options.length > 1 ? ` (option ${option.id})` : ""} on the page first: every decision must point to the evidence.</Notice>}

      <div>
        <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">Marking criteria — option {option.id}</h4>
        <ul className="space-y-2">
          {option.steps.map((s) => (
            <StepRow key={`${id}-${q.id}-${option.id}-${s.id}`} step={s} tick={ws.scheme.tick} mark={markOf(s.id)} invalidated={wasInvalidated(s.id)}
              disabled={!canMark || !hasRegion || r.state === "referred"}
              onDecide={(d, reason) => onAct(() => api.decide(id, { question_id: q.id, option_id: option.id, step_id: s.id, decision: d, reason, expected_revision: rev }))} />
          ))}
        </ul>
      </div>

      {regions.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-xs font-semibold uppercase text-slate-500">Answer regions</h4>
          {regions.map((x) => <RegionCard key={`${x.id}-${x.transcription ?? ""}`} region={x} onAct={onAct} canRead={canRead && canMark} drafts={drafts} />)}
        </div>
      )}

      {overLimit && <p className="rounded border border-amber-300 bg-amber-50 p-2 text-xs text-amber-800">
        {q.group}: {counted} parts are counted but only {q.pick} may be. Mark the extra part(s) “Not counted” to finalise.</p>}
      <div className="flex flex-wrap gap-2">
        {canMark && q.group && !notCounted[q.id] && attempted.length > 0 &&
          <Button tone="secondary" onClick={() => { const reason = prompt(`Why does ${q.id} not count? (e.g. extra attempt: only ${q.pick} of ${q.group} count)`, `extra attempt: only ${q.pick} parts of ${q.group} count`); if (reason && reason.trim().length >= 3) onAct(() => api.notCounted(id, q.id, reason, false, rev)); }}>Not counted (extra attempt)</Button>}
        {canMark && notCounted[q.id] &&
          <Button tone="secondary" onClick={() => onAct(() => api.notCounted(id, q.id, "", true, rev))}>Count again</Button>}
        {canMark && attempted.length === 0 && r.state !== "confirmed_blank" &&
          <Button tone="secondary" onClick={() => { if (confirm(`Confirm that ${q.id} was not attempted (blank)? This is different from awarding 0.`)) onAct(() => api.questionBlank(id, q.id, rev)); }}>Confirm not attempted</Button>}
        {canMark && r.state !== "referred" &&
          <Button tone="secondary" onClick={() => { const reason = prompt("Why flag this question? (it blocks finalising until resolved)"); if (reason && reason.length >= 3) onAct(() => api.refer(id, q.id, reason, rev)); }}>Flag question</Button>}
        {canAdjudicate && ws.referred[q.id] &&
          <Button tone="secondary" onClick={() => { const note = prompt("How was it resolved?"); if (note && note.length >= 3) onAct(() => api.resolve(id, q.id, note, rev)); }}>Resolve flag</Button>}
        {canAdjudicate && attempted.length > 1 && q.options.map((o) => attempted.includes(o.id) && (
          <Button key={o.id} tone="secondary" onClick={() => { const note = prompt(`Rule that option ${o.id} is marked. Cite the instruction applied:`); if (note && note.length >= 3) onAct(() => api.adjudicateOption(id, q.id, o.id, note, rev)); }}>Rule: mark option {o.id}</Button>
        ))}
      </div>

      {canMark && <RemarkBox key={`${q.id}-${ws.remarks?.[q.id]?.text ?? ""}`} initial={ws.remarks?.[q.id]?.text ?? ""} onSave={(text) => onAct(() => api.remark(id, q.id, text))} />}
      {!canMark && ws.remarks?.[q.id]?.text && <p className="text-xs text-slate-600">Teacher’s remark: {ws.remarks[q.id].text}</p>}

      <MachineSuggestions ws={ws} question={question} canAi={canAi} canAccept={canMark && hasRegion && r.state !== "referred"}
        onAccept={(optionId, stepId, decision) => onAct(() => api.decide(id, { question_id: q.id, option_id: optionId, step_id: stepId, decision, expected_revision: rev }))} />

      <div className="mt-auto rounded-lg border border-indigo-200 bg-indigo-50 p-3">
        <div className="flex items-center justify-between">
          <span className="text-sm text-indigo-900">Booklet total</span>
          <span className="text-xl font-semibold text-indigo-900">{unresolved ? "—" : ws.result.total} / {ws.result.max_total}</span>
        </div>
        <p className="text-xs text-indigo-800">{unresolved ? `${unresolved} question(s) still open: ${ws.result.unresolved.join(", ")}` : "All questions resolved."}</p>
        {canMark && <Button className="mt-2 w-full" disabled={unresolved > 0} onClick={onSignoff}>Finalise & submit evaluation</Button>}
      </div>
    </div>
  );
}

function RemarkBox({ initial, onSave }: { initial: string; onSave: (t: string) => void }) {
  const [text, setText] = useState(initial);
  return (
    <div>
      <label className="block text-xs font-semibold uppercase text-slate-500">Remark for this question</label>
      <textarea className={`${inputCls} mt-1`} rows={2} value={text} onChange={(e) => setText(e.target.value)} onBlur={() => { if (text !== initial) onSave(text); }}
        placeholder="Optional note (saved when you leave the box)" />
    </div>
  );
}
