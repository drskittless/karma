import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, type Page, type TesterBox, type TesterQuestion, type TesterState } from "../lib/api";
import { can, useAuth } from "../lib/auth";
import { forgetFiles } from "../components/PageImage";
import PageViewer, { type Overlay } from "../components/PageViewer";
import { Button, Card, Chip, ErrorBanner, Field, inputCls, Notice } from "../components/ui";

const pct = (n: number) => `${Math.round(n * 100)}%`;
type Subject = "Maths" | "English";
/** "Q6(b)(ii)" is shown the way students and schemes write it: 6(B)(ii). */
const pretty = (id: string) => id.replace(/^Q/, "").replace(/\(([a-e])\)/, (_, c: string) => `(${c.toUpperCase()})`);
const FILES = "/sheet-tester/";
// Evidence stays amber ("not matched") until a marking scheme can be compared with it.
const MATCHED = { box: "border-[3px] border-green-700 bg-green-500/20", label: "bg-green-800" };
const KINDS = {
  answer: { name: "Answers (blue)", box: "border-blue-600 bg-blue-500/10", label: "bg-blue-700" },
  evidence: { name: "Evidence, not matched (amber)", box: "border-dashed border-amber-600 bg-amber-400/20", label: "bg-amber-700" },
  final: { name: "Final answer (green when it matches the scheme)", box: "border-[3px] border-violet-700 bg-violet-500/10", label: "bg-violet-800" },
  point: { name: "Marking points seen (green)", box: "border-2 border-emerald-600 bg-emerald-400/15", label: "bg-emerald-700" },
  number: { name: "Question numbers left of the margin (purple)", box: "border-2 border-violet-600 bg-violet-400/15", label: "bg-violet-700" },
  heading: { name: "Headings, not answers (grey)", box: "border-dashed border-slate-500 bg-transparent", label: "bg-slate-500" },
  line: { name: "Text lines read (grey)", box: "border-slate-400 bg-transparent", label: "bg-slate-600" },
};

export default function SheetTesterPage() {
  const { user } = useAuth();
  const allowed = can(user, "review_answers");
  const [state, setState] = useState<TesterState | null>(null);
  const [off, setOff] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [subject, setSubject] = useState<Subject>("Maths");
  const [show, setShow] = useState({ answer: true, final: true, point: true, evidence: true, heading: true, number: true, line: false });
  const [least, setLeast] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [goto, setGoto] = useState<number | null>(null);

  const act = useCallback(async (fn: () => Promise<TesterState>) => {
    setBusy(true); setError(null);
    try { setState(await fn()); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }, []);

  useEffect(() => {
    if (!allowed) return;
    api.tester().then(setState).catch((e) => (e instanceof ApiError && e.status === 404 ? setOff(true) : setError((e as Error).message)));
    return () => forgetFiles(FILES);
  }, [allowed]);

  const found = state?.scheme_report?.questions ? state.scheme_report.subject : null;
  useEffect(() => { if (found) setSubject(found === "maths" ? "Maths" : "English"); }, [found]);      // follow the uploaded scheme

  const sheet = state?.sheet ?? null;
  const running = sheet?.status === "running" || sheet?.status === "stopping";
  useEffect(() => {
    if (busy || (!running && !state?.busy)) return;
    let live = true;
    const t = setInterval(() => api.tester().then((s) => live && setState(s)).catch((e) => live && setError((e as Error).message)), 1000);
    return () => { live = false; clearInterval(t); };
  }, [running, state?.busy, busy]);

  const pages = useMemo(() => (sheet?.pages ?? []).map((p): Page => ({
    page_no: p.page_no, revision: p.revision, sha256: `${sheet!.id}-${p.page_no}-${p.revision}`, blank_suspected: false, reason: "", current: true, booklet_id: "",
    view_sha: `${FILES}pages/${p.page_no}/image?v=${sheet!.id}-${p.revision}`,
  })), [sheet]);

  if (!allowed) return <Notice tone="warn">Only teachers and administrators can use this page.</Notice>;
  if (off) return <Notice>The Answer Sheet Tester is switched off on this computer.</Notice>;

  const boxes = (sheet?.pages ?? []).flatMap((p) => p.boxes.map((b) => ({ ...b, page_no: p.page_no })));
  const answers = boxes.filter((b) => b.kind === "answer");
  const names = new Map(answers.map((b, i) => [b.id, b.question ? `Answer ${pretty(b.question)}${b.question_from === "order" ? "?" : ""}` : `Box ${i + 1}, no number`]));
  const report = state?.scheme_report ?? null;
  const visible = (b: TesterBox) => show[b.kind] && b.confidence >= least;
  const questions = state?.questions ?? [];
  const results = [...new Map(answers.filter((a) => a.question).map((a) => [a.question!, a])).keys()].map((id) => {
    const first = answers.find((a) => a.question === id)!;
    return { id, first, s: first.suggestion ?? null, max: questions.find((q) => q.id === id)?.marks ?? "" };
  });
  const score = (id: string | null | undefined) => {
    const r = results.find((x) => x.id === id);
    return r?.s ? (r.s.marks ? ` · ${r.s.partial ? "at least " : ""}${r.s.marks} of ${r.max}` : " · teacher") : "";
  };
  const finals: Overlay[] = show.final ? results.flatMap(({ id, s }) => (s?.final_boxes ?? []).map((f, i) => ({
    id: `final-${id}-${i}`, page_no: f.page_no, box: f.box, labelBelow: true,
    className: s!.final_ok ? MATCHED.box : KINDS.final.box, labelClassName: s!.final_ok ? MATCHED.label : KINDS.final.label,
    label: `${pretty(id)} final answer${s!.final_ok ? " ✓ matches" : ""}`, detail: `read as "${s!.final}"${s!.final_expected ? `, scheme: ${s!.final_expected}` : ""}`,
  }))) : [];
  const points: Overlay[] = show.point ? results.flatMap(({ id, s }) => (s?.points ?? []).flatMap((p, n) => p.state !== "found" ? [] : p.boxes.map((b, i) => ({
    id: `point-${id}-${n}-${i}`, page_no: b.page_no, box: b.box, labelBelow: true, className: KINDS.point.box, labelClassName: KINDS.point.label,
    label: `Point ${n + 1} ✓ ${p.marks}`, detail: `question ${pretty(id)}, scheme: ${p.text}`,
  })))) : [];
  const open = (b: { id: string; page_no: number }) => { setSelected(b.id); setGoto(null); setTimeout(() => setGoto(b.page_no)); };
  const overlays: Overlay[] = boxes.filter(visible).map((b): Overlay => ({
    id: b.id, page_no: b.page_no, box: b.box, className: KINDS[b.kind].box, labelClassName: KINDS[b.kind].label, labelBelow: b.kind === "evidence",
    label: b.kind === "answer" ? `${names.get(b.id)}${score(b.question)}` : b.kind === "line" ? "Text" : b.kind === "heading" ? "Heading" : b.kind === "number" ? `No. ${b.question ? pretty(b.question) : "?"}` : "Evidence",
    detail: b.kind === "line" || b.kind === "number" ? `read as "${b.text}", reading confidence ${pct(b.confidence)}` : b.kind === "heading" ? `not an answer: "${b.text}"`
      : `${b.kind === "answer" ? "" : `in ${names.get(b.answer ?? "") ?? "?"}, not matched, `}finding confidence ${pct(b.confidence)}`,
  })).concat(finals, points);
  const missing = state?.models.filter((m) => m.problem) ?? [];
  const cannotFind = !!state?.models[0]?.problem;
  const unchecked = sheet?.pages.filter((p) => !p.checked).length ?? 0;

  const upload = (f: File | undefined) => {
    if (!f) return;
    setSelected(null); setGoto(null); forgetFiles(FILES);
    void act(() => api.testerUpload(f));
  };
  const paper = (kind: "paper" | "scheme", f: File | undefined) => { if (f) void act(() => api.testerPaper(kind, f)); };
  const chosen = answers.find((b) => b.id === selected || b.id === boxes.find((x) => x.id === selected)?.answer);
  const marked = results.flatMap((r) => (r.s ? [r.s] : []));   // one per question
  const suggested = marked.filter((s) => s.marks);
  const total = suggested.reduce((sum, s) => { const [n, d] = s.marks!.split("/").map(Number); return sum + n / (d || 1); }, 0);
  const idle = !busy && !state?.busy;
  const nothing = !sheet && !state?.paper && !state?.scheme;
  const doc = (s: "scan" | "read" | null | undefined, found: string) => (s === "read" ? found : s === "scan" ? "Uploaded. It is a scan, so KARMA reads it when you press Run." : "Nothing uploaded yet.");

  return (
    <div className="space-y-3">
      <header className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold">Answer Sheet Tester</h1>
        <Chip className="bg-amber-100 text-amber-900">Trial: suggestions, not marks</Chip>
        <div role="group" aria-label="Subject" className="flex gap-1">
          {(["Maths", "English"] as const).map((s) => (
            <Button key={s} tone={s === subject ? "primary" : "secondary"} aria-pressed={s === subject} onClick={() => setSubject(s)}>{s}</Button>
          ))}
        </div>
      </header>
      <ErrorBanner error={error} onClose={() => setError(null)} />
      {missing.length > 0 && <Notice tone="warn">
        <strong>Not available:</strong> {missing.map((m) => `${m.name} (${m.problem})`).join("; ")}. {cannotFind ? "You can still upload, view and turn pages." : "Everything else still works."}
      </Notice>}

      <Card>
        <div className="mb-3 grid gap-3 md:grid-cols-3">
          <Drop label="1. Question paper" disabled={busy || running || !state} onFile={(f) => paper("paper", f)}
            note={doc(state?.paper, questions.some((q) => q.text) ? `Read: ${questions.filter((q) => q.text).length} question(s) found.` : found === "english" ? "Uploaded. For English the questions come from the answer scheme." : "Uploaded, but KARMA found no questions in it. You can still add question numbers yourself.")} done={!!state?.paper} />
          <Drop label="2. Answer scheme (marking scheme)" disabled={busy || running || !state} onFile={(f) => paper("scheme", f)}
            note={doc(state?.scheme, !questions.some((q) => q.options.length) ? "Uploaded, but KARMA could not understand its layout. You can still type the expected answers yourself." : found === "english" ? `Read: ${questions.length} question part(s). KARMA checks option letters and short facts; the rest is for the teacher.` : `Read: ${questions.filter((q) => q.options.length).length} question(s), ${questions.filter((q) => q.expected || q.finals?.some(Boolean)).length} with an answer KARMA can check.`)} done={!!state?.scheme} />
          <Drop label="3. Student's handwritten booklet" disabled={busy || running || !state} onFile={upload}
            note={sheet ? `Uploaded: ${sheet.pages.length} page(s).` : "Nothing uploaded yet."} done={!!sheet} />
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <Button disabled={!sheet || busy || !!state?.busy || cannotFind} onClick={() => act(() => api.testerRun(subject === "Maths" ? "maths" : "english"))}>Run</Button>
          <Button tone="secondary" disabled={sheet?.status !== "running"} onClick={() => act(api.testerCancel)}>Cancel</Button>
          <Button tone="danger" disabled={nothing || busy} onClick={() => { setSelected(null); forgetFiles(FILES); void act(api.testerClear); }}>Clear all</Button>
          {running && sheet && <label className="text-sm">
            <span className="block">{sheet.status === "stopping" ? "Stopping…" : sheet.message}</span>
            <progress max={sheet.total} value={sheet.done} />
          </label>}
          {!running && state?.busy && <span className="text-sm text-slate-600">Another answer sheet is being checked. Please wait.</span>}
        </div>
        <p role="status" className="mt-2 text-sm text-slate-600">
          {busy ? "Working…" : !sheet ? "Upload the student's booklet to start. Files stay on this computer until you press Clear all, replace them or restart KARMA."
            : sheet.status === "ready" ? `${sheet.pages.length} page(s) ready. Turn any page that is not upright, then press Run.`
            : sheet.status === "done" ? `Finished: ${answers.length} answer(s) found.${unchecked ? ` ${unchecked} page(s) turned since then: press Run again.` : ""}`
            : sheet.status === "cancelled" ? `Cancelled. ${unchecked} page(s) not fully checked.` : sheet.status === "failed" ? sheet.message : ""}
        </p>
        {sheet?.problems.map((p) => <p key={p} className="text-sm text-amber-800">{p}</p>)}
      </Card>

      {report && <Notice tone={report.problems.length ? "warn" : "info"}>
        <strong>Answer scheme: {report.questions} question(s){report.parts > report.questions ? ` with ${report.parts} parts` : ""} found on {report.pages} of {report.pages_total} page(s), worth {report.marks} marks{report.printed_marks ? ` (the paper says ${report.printed_marks})` : ""}.</strong>
        {report.blocked && <span className="block font-semibold">The scheme is not complete, so KARMA suggests no marks. Upload the full scheme, or type the expected answers.</span>}
        {report.problems.map((p) => <span key={p} className="block">{p}</span>)}
      </Notice>}

      {marked.length > 0 && <Card title="Marks for each question">
        <p className="mb-2 text-sm"><strong>Suggested so far: {total} mark(s) for {suggested.length} question(s).</strong> {marked.length - suggested.length} question(s) for the teacher. Click a question to see it on the page.</p>
        <div className="max-h-96 overflow-auto"><table className="w-full text-left text-sm">
          <thead className="sticky top-0 bg-white"><tr><th className="p-1">Question</th><th className="p-1">Marks</th><th className="p-1">Final answer read</th><th className="p-1">Scheme says</th><th className="p-1">Why</th></tr></thead>
          <tbody>{results.map(({ id, first, s, max }) => (
            <tr key={id} className="border-t border-slate-200 align-top">
              <td className="p-1"><button className="font-semibold text-indigo-700 underline" onClick={() => open(first)}>{pretty(id)}</button>{first.question_from === "order" ? " ?" : ""}</td>
              <td className={`whitespace-nowrap p-1 font-semibold ${s?.marks ? "text-green-800" : "text-amber-800"}`}>{!s ? "Not checked" : s.marks ? `${s.partial ? "At least " : ""}${s.marks} of ${max}` : `Teacher${max ? ` (of ${max})` : ""}`}</td>
              <td className="p-1">{s?.final || "–"}</td>
              <td className="p-1">{s?.final_expected || "–"}</td>
              <td className="p-1 text-slate-600">{s?.reason}</td>
            </tr>))}</tbody>
        </table></div>
      </Card>}

      {sheet && <div className="grid gap-3 lg:grid-cols-[minmax(0,2fr)_minmax(18rem,1fr)]">
        <Card title="Pages">
          <div className="h-[75vh]">
            <PageViewer key={sheet.id} pages={pages} regions={[]} activeQuestion={null} drawEnabled={false} onDrawn={() => undefined} onSelectRegion={() => undefined}
              goto={goto} thumbnails overlays={overlays} selectedOverlay={selected} onSelectOverlay={setSelected}
              onRotate={running || busy ? undefined : (p, d) => { setSelected(null); void act(() => api.testerTurn(p.page_no, d)); }} />
          </div>
        </Card>
        <div className="space-y-3">
          {chosen && <AnswerCard key={`${chosen.id}-${chosen.question}`} answer={chosen} name={names.get(chosen.id)!} questions={questions} idle={idle}
            onNumber={(q) => act(() => api.testerNumber(chosen.id, q))} onQuestion={(q, m, e) => act(() => api.testerQuestion(q, m, e))}
            onSuggest={() => act(() => api.testerSuggest(subject === "Maths" ? "maths" : "english", chosen.id))} />}
          <Card title="Boxes to show">
            {(["answer", "final", "point", "evidence", "number", "heading", "line"] as const).map((k) => (
              <label key={k} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={show[k]} onChange={(e) => setShow({ ...show, [k]: e.target.checked })} /> {KINDS[k].name}
              </label>
            ))}
            <label className="mt-2 block text-sm">Hide boxes below {pct(least)} finding confidence
              <input type="range" min={0} max={1} step={0.05} value={least} onChange={(e) => setLeast(Number(e.target.value))} className="w-full" />
            </label>
          </Card>
          <Card title={`${subject}: answers found`}>
            {answers.length > 0 && <div className="mb-2 space-y-1 text-sm">
              <Button disabled={!idle || !answers.some((a) => a.question)} onClick={() => act(() => api.testerSuggest(subject === "Maths" ? "maths" : "english", null))}>Suggest marks for all numbered answers</Button>
              <p>{answers.filter((a) => a.question).length} of {answers.length} boxes have a question number.</p>
            </div>}
            <p className="mb-2 text-sm text-slate-600">Click an answer to check its question number and expected answer. Confidences are the models&apos; own scores, not their accuracy.</p>
            {answers.length === 0 ? <p className="text-sm">{sheet.status === "done" ? "No answers were found. This does not mean the sheet is blank or worth 0." : "Nothing yet. Press Run."}</p>
              : <ul className="space-y-1">{answers.map((b) => (
                <li key={b.id}>
                  <button onClick={() => open(b)} aria-current={selected === b.id || boxes.find((x) => x.id === selected)?.answer === b.id}
                    className="w-full rounded border border-slate-200 px-2 py-1.5 text-left text-sm hover:bg-slate-50 aria-[current=true]:border-indigo-600 aria-[current=true]:bg-indigo-50">
                    <strong>{names.get(b.id)}</strong> · page {b.page_no} · {b.confidence ? `finding ${pct(b.confidence)}` : "found by its written label"}
                    <span className="block text-xs">{b.question ? "" : b.note || "No question number"}{b.question_from === "read" ? "Number read by KARMA, please check" : b.question_from === "order" ? "Number not clear, please confirm" : ""}
                      {b.suggestion ? b.suggestion.marks ? ` · suggested ${b.suggestion.marks} of ${questions.find((q) => q.id === b.question)?.marks}` : " · for the teacher" : ""}</span>
                    <span className="block text-xs text-slate-600">{boxes.filter((x) => x.answer === b.id).length} piece(s) of evidence{visible(b) ? "" : " · box hidden"}</span>
                  </button>
                </li>))}</ul>}
          </Card>
        </div>
      </div>}
    </div>
  );
}

function Drop({ label, note, done, disabled, onFile }: { label: string; note: string; done: boolean; disabled: boolean; onFile: (f: File | undefined) => void }) {
  return (
    <div className={`rounded-lg border-2 border-dashed p-3 ${done ? "border-emerald-500 bg-emerald-50" : "border-slate-300 bg-slate-50"}`}>
      <Field label={label}>
        <input type="file" accept="application/pdf,image/png,image/jpeg" className={inputCls} disabled={disabled} onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />
      </Field>
      <p className="mt-1 text-xs text-slate-600">{done ? "✓ " : ""}{note} PDF, PNG or JPEG.</p>
    </div>
  );
}

function AnswerCard({ answer, name, questions, idle, onNumber, onQuestion, onSuggest }: {
  answer: TesterBox; name: string; questions: TesterQuestion[]; idle: boolean;
  onNumber: (q: string | null) => Promise<void>; onQuestion: (q: string, marks: string, expected: string) => Promise<void>; onSuggest: () => void;
}) {
  const q = questions.find((x) => x.id === answer.question);
  const [adding, setAdding] = useState("");
  const [marks, setMarks] = useState(q?.marks ?? "");
  const [expected, setExpected] = useState(q?.expected ?? "");
  const s = answer.suggestion;
  const add = async () => { const id = `Q${Number(adding)}`; await onQuestion(id, "1", ""); await onNumber(id); };
  return (
    <Card title={name}>
      <div className="space-y-3 text-sm">
        <Field label="Question number">
          <select className={inputCls} disabled={!idle} value={answer.question ?? ""} onChange={(e) => void onNumber(e.target.value || null)}>
            <option value="">Not chosen</option>
            {questions.map((x) => <option key={x.id} value={x.id}>{pretty(x.id)}{x.marks ? ` (${x.marks} marks)` : ""}</option>)}
            {answer.question && !q && <option value={answer.question}>{pretty(answer.question)}</option>}
          </select>
        </Field>
        {answer.label && <p>Label on the page, as read: <strong>{answer.label}</strong></p>}
        {answer.question_from === "order" && <div className="text-amber-800"><p>KARMA guessed this number from the order of the answers{answer.note ? `: ${answer.note}` : ""}. Please check it.</p>
          <Button tone="secondary" disabled={!idle} onClick={() => void onNumber(answer.question!)}>This number is right</Button></div>}
        {!answer.question && answer.note && <p className="text-amber-800">Not matched: {answer.note}.</p>}
        {answer.question_from === "read" && <p className="text-amber-800">KARMA read this number. Please check it.</p>}
        {!q && <div className="flex items-end gap-2">
          <Field label="Or add a question number"><input className={inputCls} inputMode="numeric" maxLength={2} value={adding} onChange={(e) => setAdding(e.target.value.replace(/\D/g, ""))} /></Field>
          <Button tone="secondary" disabled={!idle || !Number(adding) || questions.some((x) => x.id === `Q${Number(adding)}`)} onClick={() => void add()}>Add</Button>
        </div>}
        {q?.text && <p><strong>Question:</strong> {q.text}</p>}
        {q && q.options.length > 0 && <details><summary className="cursor-pointer font-medium">What the scheme says{q.page ? ` (scheme page ${q.page})` : ""}</summary>{q.rule && <p className="text-xs text-slate-600">{q.rule}</p>}
          {q.options.map((o, i) => <div key={i}>{q.options.length > 1 && <p className="mt-1 font-medium">Choice {i + 1}{q.finals?.[i] ? ` (final answer: ${q.finals[i]})` : ""}</p>}
            <ul className="list-disc pl-5">{o.map((st, j) => <li key={j}>{st.description} ({st.marks})</li>)}</ul></div>)}
        </details>}
        {q && <div className="space-y-2 rounded border border-slate-200 p-2">
          <Field label="Expected answer: the final value, such as 5, B or x = 1, y = 1. Separate alternatives with ;"><input className={inputCls} value={expected} maxLength={500} onChange={(e) => setExpected(e.target.value)} /></Field>
          <Field label="Marks"><input className={inputCls} value={marks} maxLength={10} onChange={(e) => setMarks(e.target.value)} /></Field>
          <Button tone="secondary" disabled={!idle || (marks === q.marks && expected === q.expected)} onClick={() => void onQuestion(q.id, marks, expected)}>Save expected answer</Button>
        </div>}
        <p><strong>Read by KARMA</strong>{answer.reading_confidence != null ? ` (reading confidence ${pct(answer.reading_confidence)})` : ""}:</p>
        <pre className="whitespace-pre-wrap rounded bg-slate-50 p-2 text-xs">{(s?.read.length ? s.read.map((l) => l.text).join("\n") : answer.reading) || "Nothing was read."}</pre>
        <Button disabled={!idle || !q || marks !== q.marks || expected !== q.expected} onClick={onSuggest}>Suggest marks</Button>
        {s && <Notice tone={s.marks ? "info" : "warn"}>
          {s.marks ? <strong>Suggested: {s.partial ? "at least " : ""}{s.marks} of {q?.marks}</strong> : <strong>For the teacher. No marks suggested.</strong>}
          {s.final && <span className="block">Final answer read: <strong>{s.final}</strong>{s.final_expected ? <> · scheme: <strong>{s.final_expected}</strong></> : null}</span>}
          <span className="block">{s.reason}{s.marks && s.confidence != null ? ` · matching confidence ${pct(s.confidence)}` : ""}</span>
        </Notice>}
        {s?.points && <div><p className="font-medium">Marking points</p><ol className="space-y-1">
          {s.points.map((p, i) => <li key={i} className="rounded border border-slate-200 p-1.5 text-xs">
            <strong className={p.state === "found" ? "text-green-800" : "text-amber-800"}>Point {i + 1} ({p.marks}): {p.state === "found" ? "seen in the working" : p.state === "missing" ? "not seen, please check" : "for the teacher"}</strong>
            <span className="block text-slate-600">{p.text || "The scheme prints no text for this point."}</span></li>)}
        </ol></div>}
      </div>
    </Card>
  );
}
