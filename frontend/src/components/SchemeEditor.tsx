import type { Option, Question, SchemeDoc, Step } from "../lib/api";
import { stepMarks } from "../lib/format";
import { Button, inputCls } from "./ui";

// Structured editor for a draft marking scheme. Marks are entered in ticks (multiples of the scheme's tick,
// e.g. 1/2 mark); nothing is guessed from the PDF.
export default function SchemeEditor({ doc, onChange, readOnly }: { doc: SchemeDoc; onChange: (d: SchemeDoc) => void; readOnly: boolean }) {
  const setQ = (i: number, q: Question) => onChange({ ...doc, questions: doc.questions.map((x, j) => (j === i ? q : x)) });
  const addQ = () => onChange({ ...doc, questions: [...doc.questions, { id: `Q${doc.questions.length + 1}`, section: "", title: "", choice_rule: "single", options: [{ id: "A", steps: [newStep("S1")] }] }] });
  const delQ = (i: number) => onChange({ ...doc, questions: doc.questions.filter((_, j) => j !== i) });

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3 text-sm">
        <label>Smallest mark (tick): <input disabled={readOnly} className={`${inputCls} ml-1 inline w-20`} value={doc.tick} onChange={(e) => onChange({ ...doc, tick: e.target.value })} /></label>
        <label className="flex-1">Source: <input disabled={readOnly} className={`${inputCls} ml-1 inline w-3/4`} value={doc.source} onChange={(e) => onChange({ ...doc, source: e.target.value })} /></label>
      </div>
      {doc.questions.map((q, i) => (
        <div key={i} className="rounded-md border border-slate-200 p-3">
          <div className="grid grid-cols-[6rem_6rem_1fr_6rem_10rem_auto] items-center gap-2">
            <input aria-label="Question ID" disabled={readOnly} className={inputCls} value={q.id} onChange={(e) => setQ(i, { ...q, id: e.target.value })} />
            <input aria-label="Section" disabled={readOnly} className={inputCls} placeholder="Section" value={q.section} onChange={(e) => setQ(i, { ...q, section: e.target.value })} />
            <input aria-label="Title" disabled={readOnly} className={inputCls} placeholder="Title" value={q.title} onChange={(e) => setQ(i, { ...q, title: e.target.value })} />
            <input aria-label="Question marks" disabled={readOnly} className={inputCls} placeholder="Marks" title="Question marks: steps left at 0 share them equally when you save" value={q.marks ?? ""} onChange={(e) => setQ(i, { ...q, marks: e.target.value })} />
            <select aria-label="Choice rule" disabled={readOnly} className={inputCls} value={q.choice_rule} onChange={(e) => setQ(i, { ...q, choice_rule: e.target.value })}>
              <option value="single">Single option</option>
              <option value="refer">OR: refer if both attempted</option>
              <option value="first_attempted">OR: mark first attempted</option>
            </select>
            {!readOnly && <Button tone="ghost" onClick={() => delQ(i)}>Remove</Button>}
          </div>
          {q.group && q.pick && <p className="mt-1 text-xs text-amber-700">Part of {q.group}: students answer any {q.pick} of these parts; only {q.pick} count. A sheet with more parts attempted is held for the admin's rule.</p>}
          {q.marks_from && <p className="mt-1 text-xs text-slate-500">Step marks: {q.marks_from === "answer key" ? "read from the answer key" : q.marks_from === "split equally" ? "split equally (not readable in the key) — check" : q.marks_from}</p>}
          {q.options.map((o, oi) => (
            <OptionEditor key={oi} option={o} tick={doc.tick} readOnly={readOnly}
              onChange={(no) => setQ(i, { ...q, options: q.options.map((x, j) => (j === oi ? no : x)) })}
              onRemove={q.options.length > 1 ? () => setQ(i, { ...q, options: q.options.filter((_, j) => j !== oi) }) : undefined} />
          ))}
          {!readOnly && <Button tone="ghost" className="mt-1" onClick={() => setQ(i, { ...q, choice_rule: q.choice_rule === "single" ? "refer" : q.choice_rule, options: [...q.options, { id: String.fromCharCode(65 + q.options.length), steps: [newStep("S1")] }] })}>+ OR option</Button>}
        </div>
      ))}
      {!readOnly && <Button tone="secondary" onClick={addQ}>+ Question</Button>}
    </div>
  );
}

function newStep(id: string): Step {
  return { id, ticks: 0, description: "", prerequisites: [], carry_forward: false, check_result: "", check_method: "" };
}

function OptionEditor({ option, tick, readOnly, onChange, onRemove }: { option: Option; tick: string; readOnly: boolean; onChange: (o: Option) => void; onRemove?: () => void }) {
  const setS = (i: number, s: Step) => onChange({ ...option, steps: option.steps.map((x, j) => (j === i ? s : x)) });
  return (
    <div className="mt-2 rounded border border-dashed border-slate-300 p-2">
      <div className="mb-1 flex items-center gap-2 text-xs text-slate-600">
        Option <input aria-label="Option ID" disabled={readOnly} className={`${inputCls} w-14`} value={option.id} onChange={(e) => onChange({ ...option, id: e.target.value })} />
        {onRemove && !readOnly && <Button tone="ghost" onClick={onRemove}>Remove option</Button>}
      </div>
      <table className="w-full text-xs">
        <thead className="text-left text-slate-500"><tr><th>Step</th><th>Ticks</th><th>Marks</th><th>Description (what earns the mark)</th><th>Needs</th><th>ECF</th><th>Auto-check value</th><th>Method</th><th /></tr></thead>
        <tbody>
          {option.steps.map((s, i) => (
            <tr key={i}>
              <td><input aria-label="Step ID" disabled={readOnly} className={`${inputCls} w-14`} value={s.id} onChange={(e) => setS(i, { ...s, id: e.target.value })} /></td>
              <td><input aria-label="Ticks" disabled={readOnly} type="number" min={0} className={`${inputCls} w-16`} value={s.ticks} onChange={(e) => setS(i, { ...s, ticks: Number(e.target.value) })} /></td>
              <td className="px-1 text-slate-600">{stepMarks(s, tick)}</td>
              <td><input aria-label="Description" disabled={readOnly} className={inputCls} value={s.description} onChange={(e) => setS(i, { ...s, description: e.target.value })} /></td>
              <td><input aria-label="Prerequisites" disabled={readOnly} className={`${inputCls} w-20`} placeholder="A1,A2" value={s.prerequisites.join(",")} onChange={(e) => setS(i, { ...s, prerequisites: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })} /></td>
              <td className="text-center"><input aria-label="Error carried forward" disabled={readOnly} type="checkbox" checked={s.carry_forward} onChange={(e) => setS(i, { ...s, carry_forward: e.target.checked })} /></td>
              <td><input aria-label="Check value" disabled={readOnly} className={`${inputCls} w-20`} value={s.check_result} onChange={(e) => setS(i, { ...s, check_result: e.target.value })} /></td>
              <td><input aria-label="Check method" disabled={readOnly} className={`${inputCls} w-28`} value={s.check_method} onChange={(e) => setS(i, { ...s, check_method: e.target.value })} /></td>
              <td>{!readOnly && option.steps.length > 1 && <Button tone="ghost" onClick={() => onChange({ ...option, steps: option.steps.filter((_, j) => j !== i) })}>✕</Button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!readOnly && <Button tone="ghost" onClick={() => onChange({ ...option, steps: [...option.steps, newStep(`S${option.steps.length + 1}`)] })}>+ Step</Button>}
    </div>
  );
}
