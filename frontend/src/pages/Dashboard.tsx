import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, type BookletSummary, type Exam, type RefDocs } from "../lib/api";
import { can, useAuth } from "../lib/auth";
import { useDemoMode } from "../lib/mode";
import { DocStatus } from "../components/Documents";
import { Button, Card, Chip, ErrorBanner, Field, inputCls, Notice } from "../components/ui";

const ROLE_HINT: Record<string, string> = {
  admin: "Create exams · upload the question paper and Official Answer Key · check and activate the scheme · assign teachers and scanners · publish results",
  teacher: "Your assigned exams · upload Student Answer Sheets (or receive them from a scanner) · check pages · evaluate · finalise",
  scanner: "Your assigned exams · scan or import Student Answer Sheets · check page quality · send to the teacher · complete rescan requests",
};

export default function Dashboard() {
  const { user } = useAuth();
  const [exams, setExams] = useState<Exam[]>([]);
  const [booklets, setBooklets] = useState<BookletSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [hwr, setHwr] = useState<string>("");
  const [demo] = useDemoMode();

  const refresh = useCallback(() => {
    Promise.all([api.exams(demo), api.booklets(demo), api.health()])
      .then(([e, b, h]) => { setExams(e); setBooklets(b); setHwr(h.machine_reading); })
      .catch((e) => setError(e.message));
  }, [demo]);
  useEffect(refresh, [refresh]);
  useEffect(() => {                                  // follow background processing of uploaded booklets
    if (!booklets.some((b) => b.document && (b.document.status === "queued" || b.document.status === "processing"))) return;
    const t = setTimeout(refresh, 3000);
    return () => clearTimeout(t);
  }, [booklets, refresh]);

  return (
    <div className="space-y-4">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">{demo ? "Demo dashboard (synthetic examples)" : user?.role === "admin" ? "Administrator dashboard" : user?.role === "teacher" ? "Teacher dashboard" : "Scanner dashboard"}</h1>
          <p className="text-sm text-slate-500">{ROLE_HINT[user?.role ?? ""]}</p>
        </div>
        <span className="text-xs text-slate-500">Machine handwriting reading: <b>{hwr || "…"}</b> (raw readings must be confirmed)</span>
      </div>
      <ErrorBanner error={error} onClose={() => setError(null)} />
      {can(user, "configure") && <NewExam demo={demo} onCreated={refresh} onError={setError} />}
      {exams.length === 0 && <Notice>{demo ? "No demo exams. An administrator can create one above while Demo mode is on (synthetic material only)." : `No exams yet. ${can(user, "configure") ? "Create one above, then upload the documents." : "The administrator has not assigned an exam to you yet."}`}</Notice>}
      {exams.length > 0 && !exams.some((e) => !e.closed) && !can(user, "configure") && <Notice>No open exams are assigned to you. The exams below are closed (kept for records). Ask the administrator to assign you to the current exam.</Notice>}
      {exams.filter((e) => !e.closed).map((e) => (
        <ExamCard key={e.id} exam={e} booklets={booklets.filter((b) => b.exam_id === e.id)} onChange={refresh} onError={setError} />
      ))}
      {exams.some((e) => e.closed) && (
        <details className="rounded-lg border border-slate-200 bg-white p-3">
          <summary className="cursor-pointer text-sm font-semibold text-slate-700">Closed exams ({exams.filter((e) => e.closed).length}) — kept for records, no further checking{can(user, "configure") ? ". The administrator can delete a closed exam permanently to clear exam history." : ""}</summary>
          <div className="mt-3 space-y-3">
            {exams.filter((e) => e.closed).map((e) => (
              <ExamCard key={e.id} exam={e} booklets={booklets.filter((b) => b.exam_id === e.id)} onChange={refresh} onError={setError} />
            ))}
          </div>
        </details>
      )}
    </div>
  );
}

function NewExam({ demo, onCreated, onError }: { demo: boolean; onCreated: () => void; onError: (s: string) => void }) {
  const [setId, setSetId] = useState("");
  const [title, setTitle] = useState("");
  const [pages, setPages] = useState(4);
  const [assignAll, setAssignAll] = useState(true);
  const [meta, setMeta] = useState({ class_name: "", subject: "", session_name: "", exam_date: "", duration_minutes: "", max_marks: "", pass_marks: "" });
  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api.createExam({ set_id: setId, title, expected_pages: pages, demo, assign_all: assignAll, ...meta, duration_minutes: meta.duration_minutes ? Number(meta.duration_minutes) : null });
      setSetId(""); setTitle(""); onCreated();
    } catch (err) { onError((err as Error).message); }
  }
  const m = (k: keyof typeof meta, label: string, ph = "", type = "text") => <Field label={label}><input className={inputCls} type={type} value={meta[k]} placeholder={ph} onChange={(e) => setMeta({ ...meta, [k]: e.target.value })} /></Field>;
  return (
    <Card title={demo ? "Create demo exam (synthetic material only)" : "Create exam"}>
      <form onSubmit={submit} className="grid grid-cols-1 items-end gap-3 md:grid-cols-[1fr_2fr_auto_auto]">
        <Field label="Question-paper set ID"><input className={inputCls} value={setId} onChange={(e) => setSetId(e.target.value)} placeholder="X-MATHS-STD-041-SQP-2025-26" required /></Field>
        <Field label="Title"><input className={inputCls} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Class X Mathematics (Standard)" required /></Field>
        <Field label="Pages per booklet"><input className={inputCls} type="number" min={1} max={64} value={pages} onChange={(e) => setPages(Number(e.target.value))} /></Field>
        <Button type="submit">Create</Button>
        <div className="grid grid-cols-2 gap-3 md:col-span-4 md:grid-cols-7">
          {m("class_name", "Class", "X")}{m("subject", "Subject", "Mathematics")}{m("session_name", "Session", "2026-27")}
          {m("exam_date", "Date", "", "date")}{m("duration_minutes", "Duration (min)", "180")}{m("max_marks", "Maximum marks", "80")}{m("pass_marks", "Pass marks", "27")}
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-700 md:col-span-4">
          <input type="checkbox" checked={assignAll} onChange={(e) => setAssignAll(e.target.checked)} />
          Assign to all active teachers and scanners (change later in Users &amp; assignments)
        </label>
      </form>
    </Card>
  );
}

function status(b: BookletSummary): { text: string; cls: string } {
  if (b.published) return { text: "Result published", cls: "bg-emerald-200 text-emerald-900" };
  if (b.returned) return { text: `Returned: ${b.returned_reason ?? ""}`, cls: "bg-rose-100 text-rose-800" };
  if (b.exported) return { text: "Finalised by teacher", cls: "bg-emerald-100 text-emerald-800" };
  if (b.stale_export) return { text: "Changed after finalising", cls: "bg-rose-100 text-rose-800" };
  if (b.marking_started) return { text: `Marking · ${b.unresolved} open`, cls: "bg-indigo-100 text-indigo-800" };
  if (b.released) return { text: "Ready to evaluate", cls: "bg-sky-100 text-sky-800" };
  return { text: `Capture · ${b.discrepancies} issue${b.discrepancies === 1 ? "" : "s"}`, cls: "bg-amber-100 text-amber-800" };
}

function ExamCard({ exam, booklets, onChange, onError }: { exam: Exam; booklets: BookletSummary[]; onChange: () => void; onError: (s: string) => void }) {
  const { user } = useAuth();
  const nav = useNavigate();
  const signed = exam.schemes?.find((s) => s.status === "signed");
  const [bid, setBid] = useState("");
  const [roll, setRoll] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "capture" | "evaluate" | "done">("all");
  const refDocs = (exam.documents ?? {}) as Partial<RefDocs>;

  const closeOrReopen = async () => {
    const reopening = !!exam.closed;
    const reason = prompt(reopening
      ? `Reopen "${exam.title}" for checking? Give the reason (kept in the audit log):`
      : `Close checking for "${exam.title}"? No more uploads, marking or sign-off until reopened. Everything is kept. Give the reason:`);
    if (!reason) return;
    if (reason.trim().length < 3) { onError("Please give a reason of at least 3 characters."); return; }
    try { await (reopening ? api.reopenExam(exam.id, reason) : api.closeExam(exam.id, reason)); onChange(); }
    catch (err) { onError((err as Error).message); }
  };

  const deletePermanently = async () => {
    const typed = prompt(`Permanently delete "${exam.title}" and ALL its data: answer sheets, page images, marks, results, documents and schemes. This cannot be undone in the app (a database backup is kept on the server; the audit log keeps a record of the deletion).\n\nType the set ID to confirm: ${exam.set_id}`);
    if (typed === null) return;
    if (typed.trim() !== exam.set_id) { onError("Not deleted: the set ID typed did not match."); return; }
    try {
      const r = await api.deleteExam(exam.id, typed.trim());
      alert(`Deleted ${r.deleted}: ${r.answer_sheets} answer sheet(s), ${r.documents} document(s), ${r.files_removed} file(s).${r.backup ? ` Backup: ${r.backup}` : ""}`);
      onChange();
    } catch (err) { onError((err as Error).message); }
  };
  const unassigned = can(user, "configure") && !exam.closed && exam.assigned && exam.assigned.teacher === 0;

  // One file: the booklet ID typed in. Several files (bulk): each file's name (without extension) is its booklet ID.
  async function upload(e: FormEvent) {
    e.preventDefault();
    if (!files.length) return;
    const failed: string[] = [];
    let last: number | null = null;
    for (const [i, f] of files.entries()) {
      const id = files.length === 1 ? bid : "";                 // empty = the server gives a random booklet ID
      setBusy(`Uploading ${i + 1} of ${files.length}…`);
      try { last = (await api.uploadBooklet(exam.id, id, f, files.length === 1 ? roll : "")).id; }
      catch (err) { failed.push(`${f.name}: ${(err as Error).message}`); }
    }
    setBusy(null); setBid(""); setRoll(""); setFiles([]); onChange();
    if (failed.length) onError(`Not uploaded — ${failed.join(" · ")}`);
    else if (files.length === 1 && last !== null) nav(`/booklets/${last}/capture`);
  }
  const inTab = (b: BookletSummary, k: string) => k === "all" || (k === "capture" ? !b.released : k === "evaluate" ? b.released && !b.exported : b.exported);
  const shown = booklets.filter((b) => inTab(b, filter));

  return (
    <Card
      title={<span>{exam.title} <span className="font-normal text-slate-500">· {exam.set_id} · {exam.expected_pages} pages</span></span>}
      actions={<>
        {can(user, "view_answer_key") && <Link to={`/exams/${exam.id}`}><Button tone="secondary">{can(user, "configure") ? "Exam setup: documents & scheme" : "Question paper & Official Answer Key"}</Button></Link>}
        {can(user, "configure") && <Button tone={exam.closed ? "success" : "danger"} onClick={closeOrReopen}>{exam.closed ? "Reopen exam" : "Close exam"}</Button>}
        {can(user, "configure") && exam.closed && <Button tone="danger" onClick={deletePermanently}>Delete permanently</Button>}
      </>}
    >
      {unassigned && <div className="mb-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900"><b>No teacher is assigned</b> — teachers cannot see this exam. <Link className="underline" to="/users">Assign in Users &amp; assignments</Link>.</div>}
      {exam.closed && <div className="mb-3 rounded-md border border-slate-300 bg-slate-100 px-3 py-2 text-sm text-slate-700"><b>Closed</b> by {exam.closed_by}{exam.closed_at ? ` on ${new Date(exam.closed_at).toLocaleString()}` : ""}: “{exam.closed_reason}”. Read-only — results and marksheets remain available.</div>}
      {can(user, "view_answer_key") && <div className="mb-3 flex flex-wrap gap-2 text-xs">
        <span className="flex items-center gap-1">Question paper <DocStatus doc={refDocs.question_paper} /></span>
        <span className="flex items-center gap-1">Official Answer Key <DocStatus doc={refDocs.answer_key} /></span>
        <Chip className={signed ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"}>{signed ? `Scheme ${signed.version} active` : "No active scheme yet"}</Chip>
        {exam.ai_suggestions && <Chip className="bg-violet-100 text-violet-800">AI suggestions on</Chip>}
      </div>}
      <div className="mb-2 flex gap-1 text-xs" role="tablist">
        {([["all", "All"], ["capture", "Page checks"], ["evaluate", "To evaluate"], ["done", "Finalised"]] as const).map(([k, label]) => (
          <button key={k} role="tab" aria-selected={filter === k} onClick={() => setFilter(k)} className={`rounded px-2 py-0.5 ${filter === k ? "bg-indigo-700 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}`}>
            {label} ({booklets.filter((b) => inTab(b, k)).length})</button>))}
      </div>
      <table className="w-full text-sm">
        <thead className="text-left text-xs uppercase text-slate-500"><tr><th className="py-1">Answer sheet</th><th>Roll no.</th><th>Pages</th><th>Processing</th><th>Status</th><th className="text-right">Open</th></tr></thead>
        <tbody>
          {shown.length === 0 && <tr><td colSpan={6} className="py-2 text-slate-400">No answer sheets here.</td></tr>}
          {shown.map((b) => {
            const s = status(b);
            return (
              <tr key={b.id} className="border-t border-slate-100">
                <td className="py-1.5 font-mono">{b.booklet_id}{!!b.open_rescans && <Chip className="ml-1 bg-amber-100 text-amber-800">rescan requested</Chip>}</td>
                <td>{b.roll_number || "—"}</td>
                <td>{b.pages}</td>
                <td><DocStatus doc={b.document} /></td>
                <td><Chip className={s.cls}>{s.text}</Chip></td>
                <td className="space-x-1 text-right">
                  <Link to={`/booklets/${b.id}/capture`}><Button tone="ghost">Pages</Button></Link>
                  {exam.ai_suggestions && b.released && !b.exported && can(user, "mark") && <Link to={`/booklets/${b.id}/review`}><Button tone="ghost">Quick review</Button></Link>}
                  {b.marking_started && can(user, "review_answers") && <Link to={`/booklets/${b.id}/mark`}><Button tone="ghost">{can(user, "mark") ? "Evaluate" : "View evaluation"}</Button></Link>}
                  {b.exported && can(user, "review_answers") && <Link to={`/booklets/${b.id}/report`}><Button tone="ghost">Marksheet</Button></Link>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {can(user, "capture") && !exam.closed && (
        <form onSubmit={upload} className="mt-3 grid grid-cols-1 items-end gap-3 border-t border-slate-100 pt-3 md:grid-cols-[1fr_1fr_2fr_auto]">
          <Field label="Booklet ID (empty = random)"><input className={inputCls} value={files.length > 1 ? "random IDs" : bid} disabled={files.length > 1} onChange={(e) => setBid(e.target.value)} placeholder="random" pattern="[A-Za-z0-9._\-]*|random IDs" /></Field>
          <Field label="Roll number (optional)"><input className={inputCls} value={roll} disabled={files.length > 1} onChange={(e) => setRoll(e.target.value)} placeholder="2611042" pattern="[A-Za-z0-9/._\-]*" /></Field>
          <Field label="Student Answer Sheets: one PDF per student; select all files at once"><input className={inputCls} type="file" multiple accept="application/pdf,image/png,image/jpeg,image/tiff" onChange={(e) => setFiles([...(e.target.files ?? [])])} required /></Field>
          <Button type="submit" disabled={!!busy || !files.length}>{busy ?? (files.length > 1 ? `Upload ${files.length} sheets` : "Upload answer sheet")}</Button>
        </form>
      )}
    </Card>
  );
}
