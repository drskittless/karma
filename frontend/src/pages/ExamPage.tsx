import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Doc, type Exam, type ExamMeta, type Reader, type RefDocs, type SchemeDoc, type SchemeRow } from "../lib/api";
import { DocMeta, DocStatus, DocumentPages } from "../components/Documents";
import { can, useAuth } from "../lib/auth";
import { marks } from "../lib/format";
import SchemeEditor from "../components/SchemeEditor";
import { Button, Card, Chip, ErrorBanner, Field, inputCls, Notice } from "../components/ui";

const STATUS_STYLE = { draft: "bg-amber-100 text-amber-800", reviewed: "bg-sky-100 text-sky-800", signed: "bg-emerald-100 text-emerald-800" };
const STATUS_LABEL = { draft: "draft", reviewed: "reviewed (legacy)", signed: "active" };

export default function ExamPage() {
  const id = Number(useParams().id);
  const { user } = useAuth();
  const [exam, setExam] = useState<Exam | null>(null);
  const [selected, setSelected] = useState<SchemeRow | null>(null);
  const [draft, setDraft] = useState<SchemeDoc | null>(null);
  const [schemeText, setSchemeText] = useState("");
  const [pdfUrl, setPdfUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [polls, setPolls] = useState(0);              // counts refresh attempts, so a failed one is retried
  const [viewDoc, setViewDoc] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const e = await api.exam(id);
      setExam(e);
      if (can(user, "view_answer_key")) setSchemeText((await api.schemeText(id)).text);
      setDocs(await api.examDocuments(id));
      if (selected) { const s = e.schemes?.find((x) => x.id === selected.id) ?? null; setSelected(s); setDraft(s?.doc ?? null); }
    } catch (err) { setError((err as Error).message); }
    finally { setPolls((n) => n + 1); }
  }, [id, selected, user]);
  useEffect(() => { refresh(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {                                  // follow background processing until it finishes
    if (!docs.some((d) => d.status === "queued" || d.status === "processing")) return;
    const t = setTimeout(refresh, 2500);
    return () => clearTimeout(t);
  }, [docs, polls, refresh]);

  const run = async (f: () => Promise<unknown>, ok?: string) => {
    setError(null); setInfo(null);
    try { await f(); if (ok) setInfo(ok); await refresh(); } catch (err) { setError((err as Error).message); }
  };
  const pick = (s: SchemeRow) => { setSelected(s); setDraft(s.doc ?? null); };
  const showPdf = async (sha: string | null) => { if (sha) setPdfUrl(await api.fileUrl(sha)); };

  if (!exam) return <ErrorBanner error={error} />;
  const editable = selected?.status === "draft" && can(user, "configure");
  const refDocs = (exam.documents ?? {}) as Partial<RefDocs>;

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <Link to="/" className="text-sm text-indigo-700">← Dashboard</Link>
        <h1 className="text-xl font-semibold">{exam.title} <span className="text-base font-normal text-slate-500">· {exam.set_id}</span></h1>
      </div>
      <ErrorBanner error={error} onClose={() => setError(null)} />
      {info && <Notice>{info}</Notice>}
      {can(user, "configure") && <ExamSettings key={exam.id} exam={exam} run={run} />}
      {!can(user, "configure") && <p className="text-sm text-slate-600">{[exam.class_name && `Class ${exam.class_name}`, exam.subject, exam.session_name, exam.exam_date, exam.duration_minutes && `${exam.duration_minutes} min`, exam.max_marks && `max ${exam.max_marks}`, exam.pass_marks && `pass ${exam.pass_marks}`].filter(Boolean).join(" · ")}{can(user, "configure") ? "" : " · official documents are read-only"}</p>}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card title="Official documents: question paper & Official Answer Key">
          <div className="space-y-3 text-sm">
            <Upload label="Question paper (PDF)" doc={refDocs.question_paper} canEdit={can(user, "upload_reference")}
              onFile={(f) => run(() => api.uploadQuestionPaper(id, f), "Question paper uploaded; processing pages.")} onView={() => showPdf(exam.question_paper_sha)} onPages={() => setViewDoc(refDocs.question_paper?.doc_id ?? null)} />
            <Upload label="Official Answer Key / marking scheme (PDF)" doc={refDocs.answer_key} canEdit={can(user, "upload_reference")}
              onFile={(f) => run(async () => {
                const r = await api.uploadSchemePdf(id, f);
                if (r.draft_scheme) pick(r.draft_scheme);
                if (r.draft_scheme) setTimeout(() => setInfo(`Answer key uploaded. Scheme ${r.draft_scheme!.version} was drafted from it: ${r.auto_activation}.`), 0);
                else if (r.note) setTimeout(() => setInfo(r.note), 0);
              }, "Answer key uploaded; processing pages. Its text is available for the scheme draft.")}
              onView={() => showPdf(exam.scheme_pdf_sha)} onPages={() => setViewDoc(refDocs.answer_key?.doc_id ?? null)} />
            <p className="text-xs text-slate-500">
              Marks follow the Official Answer Key. Uploading it fills in a scheme draft automatically: question marks come from the paper and key, printed step marks are kept, and steps without them share the question's marks equally;
              the administrator checks every question, step, OR choice and partial mark against the key, then activates the scheme once the checks pass.
              Only the active version is used for marking, and the key is shown read-only beside every Student Answer Sheet.
            </p>
          </div>
        </Card>
        <Card title="Scheme versions">
          <ul className="mb-3 space-y-1 text-sm">
            {(exam.schemes ?? []).map((s) => (
              <li key={s.id}>
                <button className={`flex w-full items-center justify-between rounded px-2 py-1 hover:bg-slate-50 ${selected?.id === s.id ? "bg-indigo-50" : ""}`} onClick={() => pick(s)}>
                  <span className="font-mono">{s.version}</span>
                  <span className="text-xs text-slate-500">{marks(s.max_marks)} marks · author {s.author}{s.signer ? ` · activated by ${s.signer}` : ""}</span>
                  <Chip className={STATUS_STYLE[s.status]}>{STATUS_LABEL[s.status]}</Chip>
                </button>
                {s.status === "draft" && s.auto_activation && <p className="px-2 text-xs text-amber-700">Not activated automatically: {s.auto_activation.replace(/^left as a draft: /, "")}</p>}
              </li>
            ))}
            {!exam.schemes?.length && <li className="text-slate-400">No scheme versions yet.</li>}
          </ul>
          {can(user, "configure") && (
            <p className="border-t border-slate-100 pt-3 text-xs text-slate-500">
              The marking scheme is made automatically from the Official Answer Key and activated when all checks pass. If a check fails, or marking has already started, it stays a draft with the reason shown.
            </p>
          )}
        </Card>
      </div>

      {selected && draft && (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[2fr_1fr]">
          <Card title={`Scheme ${selected.version} — ${STATUS_LABEL[selected.status]}`} actions={<>
            {editable && <Button onClick={() => run(() => api.saveScheme(selected.id, draft), "Draft saved. Steps without marks got an equal share of their question's marks.")}>Save draft</Button>}
            {editable && <Button tone="secondary" title="Every question's marks are shared equally among its steps (replaces the step marks)"
              onClick={() => { if (confirm("Replace every step's marks with an equal share of its question's marks?")) run(() => api.saveScheme(selected.id, draft, true), "Marks split equally among the steps of every question. Check them before activating."); }}>Split marks equally</Button>}
            {selected.status === "draft" && can(user, "activate_scheme") && <Button tone="success" disabled={!!selected.incomplete?.length}
              title={selected.incomplete?.length ? "Fix the listed problems first" : "Save the draft first; activation locks this version"}
              onClick={() => { if (confirm("Activate this scheme? It becomes read-only and is used for all marking of this exam.")) run(() => api.activateScheme(selected.id), "Scheme activated. Answer sheets can now be evaluated with this version."); }}>Activate scheme</Button>}
          </>}>
            {!!selected.incomplete?.length && <Notice tone="warn">Before activation: {selected.incomplete.slice(0, 6).join("; ")}{selected.incomplete.length > 6 ? ` (+${selected.incomplete.length - 6} more)` : ""}</Notice>}
            {selected.fingerprint && <p className="mb-2 font-mono text-xs text-slate-500">fingerprint {selected.fingerprint.slice(0, 16)}…</p>}
            <SchemeEditor doc={draft} onChange={setDraft} readOnly={!editable} />
          </Card>
          <Card title="Reference: Official Answer Key text">
            {schemeText.trim()
              ? <pre className="max-h-[70vh] overflow-auto whitespace-pre-wrap text-xs text-slate-700">{schemeText}</pre>
              : <p className="text-sm text-slate-500">No text layer. Use “View” to read the scanned PDF while entering steps.</p>}
          </Card>
        </div>
      )}

      {docs.length > 0 && (
        <Card title="Uploaded documents (all versions)">
          <ul className="space-y-2">{docs.filter((d) => d.kind !== "answer_booklet").map((d) => (
            <li key={d.doc_id} className={d.superseded ? "opacity-60" : ""}>
              <DocMeta doc={d} canProcess={can(user, "upload_reference") && !d.superseded} onProcessed={refresh} />
              {d.superseded && <span className="text-xs text-slate-500">replaced by a newer upload</span>}
            </li>))}
          </ul>
        </Card>
      )}

      {viewDoc && (
        <Card title="Processed pages and extracted text" actions={<Button tone="secondary" onClick={() => setViewDoc(null)}>Close</Button>}>
          <div className="h-[80vh]"><DocumentPages docId={viewDoc} empty="" /></div>
        </Card>
      )}

      {pdfUrl && (
        <Card title="Document viewer" actions={<Button tone="secondary" onClick={() => setPdfUrl(null)}>Close</Button>}>
          <iframe title="PDF" src={pdfUrl} className="h-[80vh] w-full rounded border" />
        </Card>
      )}
    </div>
  );
}

function Upload({ label, doc, canEdit, onFile, onView, onPages }: { label: string; doc: Doc | null | undefined; canEdit: boolean; onFile: (f: File) => void; onView: () => void; onPages: () => void }) {
  const sha = doc?.sha256;
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="flex flex-wrap items-center gap-2">{label}: <DocStatus doc={doc} /></span>
      <span className="flex gap-2">
        {sha && <Button tone="secondary" onClick={onView}>Original PDF</Button>}
        {sha && <Button tone="secondary" onClick={onPages}>Pages & text</Button>}
        {canEdit && (
          <label className="cursor-pointer rounded-md bg-indigo-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-800">
            {sha ? "Replace" : "Upload"}
            <input type="file" accept="application/pdf" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); }} />
          </label>
        )}
      </span>
    </div>
  );
}

function ExamSettings({ exam, run }: { exam: Exam; run: (f: () => Promise<unknown>, ok?: string) => Promise<void> }) {
  const [m, setM] = useState<ExamMeta>({});
  const v = <K extends keyof ExamMeta>(k: K) => (m[k] ?? exam[k] ?? "") as string | number;
  const set = (k: keyof ExamMeta, val: string) => setM({ ...m, [k]: k === "duration_minutes" || k === "expected_pages" ? (val ? Number(val) : null) : val });
  const [ref, setRef] = useState("");
  const [savingAutoMark, setSavingAutoMark] = useState(false);
  return (
    <details className="rounded-lg border border-slate-200 bg-white p-3" open={!exam.max_marks}>
      <summary className="cursor-pointer text-sm font-semibold text-slate-800">Exam details & AI setting</summary>
      <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
        {([["title", "Title"], ["class_name", "Class"], ["subject", "Subject"], ["session_name", "Session"], ["exam_date", "Date"],
          ["duration_minutes", "Duration (min)"], ["max_marks", "Maximum marks"], ["pass_marks", "Pass marks"]] as const).map(([k, label]) => (
          <Field key={k} label={label}><input className={inputCls} type={k === "exam_date" ? "date" : k === "duration_minutes" ? "number" : "text"} value={v(k)} onChange={(e) => set(k, e.target.value)} /></Field>
        ))}
      </div>
      <div className="mt-2 flex items-center gap-2">
        <Button disabled={!Object.keys(m).length} onClick={() => run(async () => { await api.editExam(exam.id, m); setM({}); }, "Exam details saved.")}>Save details</Button>
        <span className="text-xs text-slate-500">If maximum marks are set, a scheme can only be activated when its total matches.</span>
      </div>
      <div className="mt-3 flex flex-wrap items-end gap-3 text-sm">
        <Field label="Handwriting reader for answers">
          <select className={inputCls} value={exam.reader ?? ""} onChange={(e) => run(() => api.setReader(exam.id, e.target.value as Reader), "Reader saved. It applies to sheets processed from now on.")}>
            <option value="">Automatic from subject</option>
            <option value="text">Text</option>
            <option value="maths">Maths</option>
          </select>
        </Field>
        <span className="text-xs text-slate-500">Now reading answers as: <b>{exam.reader_kind === "maths" ? "Maths" : "Text"}</b>{exam.reader ? " (set by admin)" : " (from the subject)"}</span>
      </div>
      <div className="mt-4 rounded border border-indigo-200 bg-indigo-50 p-3 text-sm">
        <label className="inline-flex items-center gap-2 font-semibold">
          <input type="checkbox" checked={!!exam.auto_mark} disabled={exam.closed || savingAutoMark}
            aria-describedby="auto-mark-help" onChange={async (event) => {
              const enabled = event.currentTarget.checked;
              setSavingAutoMark(true);
              await run(() => api.editExam(exam.id, { auto_mark: enabled }), `Auto-marking switched ${enabled ? "on" : "off"}.`);
              setSavingAutoMark(false);
            }} />
          Auto-mark confirmed answer regions
        </label>
        <p id="auto-mark-help" className="mt-1 text-xs text-indigo-900">
          Eligible decisions can enter the marks directly. The current test service refers unscripted answers to the teacher.
          Teachers can override automatic decisions and still sign off every booklet.
        </p>
      </div>
      <div className="mt-4 rounded border border-violet-200 bg-violet-50 p-3 text-sm">
        <b>AI suggestions for this exam: {exam.ai_suggestions ? `ON (authorisation ${exam.ai_authorisation_ref}, by ${exam.ai_enabled_by})` : "OFF"}</b>
        <p className="mt-1 text-xs text-violet-900">When on, teachers may ask for machine step suggestions and see them beside their own decision. Suggestions never change marks and the teacher always finalises. Turn on only with a written authorisation from the examination authority. Suggestions are produced by local models on this machine; no page images, scheme or answer key leave it.</p>
        {exam.ai_suggestions
          ? <div className="mt-2 flex flex-wrap items-end gap-3">
              <Button tone="secondary" onClick={() => run(() => api.setAi(exam.id, false), "AI suggestions switched off.")}>Switch off</Button>
              <Field label={`Teacher checks steps below (now ${Math.round((exam.review_threshold ?? 0.9) * 100)}%)`}>
                <select className={inputCls} value={exam.review_threshold ?? 0.9} onChange={(e) => run(() => api.setThreshold(exam.id, Number(e.target.value)), "Cut-off saved. Use “Score again” on a sheet to apply it.")}>
                  {[0.99, 0.95, 0.9, 0.85, 0.8, 0.7].map((v) => <option key={v} value={v}>{Math.round(v * 100)}%{v === 0.9 ? " (strict default)" : v < 0.85 ? " (fewer checks, more risk)" : ""}</option>)}
                </select>
              </Field>
            </div>
          : <div className="mt-2 flex flex-wrap items-end gap-2">
              <Field label="Written authorisation reference"><input className={inputCls} value={ref} onChange={(e) => setRef(e.target.value)} placeholder="BOARD-AUTH-2027-001" /></Field>
              <Button disabled={ref.trim().length < 5} onClick={() => { if (confirm("Switch on AI suggestions for this exam? Teachers will see machine suggestions; marks stay theirs.")) run(() => api.setAi(exam.id, true, ref), "AI suggestions switched on."); }}>Switch on</Button>
            </div>}
      </div>
    </details>
  );
}
