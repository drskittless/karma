import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, type Page, type TesterBox, type TesterState } from "../lib/api";
import { can, useAuth } from "../lib/auth";
import { forgetFiles } from "../components/PageImage";
import PageViewer, { type Overlay } from "../components/PageViewer";
import { Button, Card, Chip, ErrorBanner, Field, inputCls, Notice } from "../components/ui";

const pct = (n: number) => `${Math.round(n * 100)}%`;
type Subject = "Maths" | "English";
const FILES = "/sheet-tester/";
// Evidence stays amber ("not matched") until a marking scheme can be compared with it.
const KINDS = {
  answer: { name: "Answers (blue)", box: "border-blue-600 bg-blue-500/10", label: "bg-blue-700" },
  evidence: { name: "Evidence, not matched (amber)", box: "border-dashed border-amber-600 bg-amber-400/20", label: "bg-amber-700" },
};

export default function SheetTesterPage() {
  const { user } = useAuth();
  const allowed = can(user, "review_answers");
  const [state, setState] = useState<TesterState | null>(null);
  const [off, setOff] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [subject, setSubject] = useState<Subject>("Maths");
  const [show, setShow] = useState({ answer: true, evidence: true });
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
  const number = new Map(answers.map((b, i) => [b.id, i + 1]));
  const visible = (b: TesterBox) => show[b.kind] && b.confidence >= least;
  const overlays: Overlay[] = boxes.filter(visible).map((b) => ({
    id: b.id, page_no: b.page_no, box: b.box, className: KINDS[b.kind].box, labelClassName: KINDS[b.kind].label, labelBelow: b.kind === "evidence",
    label: b.kind === "answer" ? `Answer ${number.get(b.id)}` : "Evidence",
    detail: `${b.kind === "answer" ? "" : `in answer ${number.get(b.answer ?? "") ?? "?"}, not matched, `}finding confidence ${pct(b.confidence)}`,
  }));
  const missing = state?.models.filter((m) => m.problem) ?? [];
  const cannotFind = !!state?.models[0]?.problem;
  const unchecked = sheet?.pages.filter((p) => !p.checked).length ?? 0;

  const upload = (f: File | undefined) => {
    if (!f) return;
    setSelected(null); setGoto(null); forgetFiles(FILES);
    void act(() => api.testerUpload(f));
  };
  const open = (b: { id: string; page_no: number }) => { setSelected(b.id); setGoto(null); setTimeout(() => setGoto(b.page_no)); };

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
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Answer sheet (PDF, PNG or JPEG)">
            <input type="file" accept="application/pdf,image/png,image/jpeg" className={inputCls} disabled={busy || running || !state}
              onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
          </Field>
          <Button disabled={!sheet || busy || !!state?.busy || cannotFind} onClick={() => act(api.testerRun)}>Run</Button>
          <Button tone="secondary" disabled={sheet?.status !== "running"} onClick={() => act(api.testerCancel)}>Cancel</Button>
          <Button tone="danger" disabled={!sheet || busy} onClick={() => { setSelected(null); forgetFiles(FILES); void act(api.testerClear); }}>Clear all</Button>
          {running && sheet && <label className="text-sm">
            <span className="block">{sheet.status === "stopping" ? "Stopping…" : sheet.message}</span>
            <progress max={sheet.total} value={sheet.done} />
          </label>}
          {!running && state?.busy && <span className="text-sm text-slate-600">Another answer sheet is being checked. Please wait.</span>}
        </div>
        <p role="status" className="mt-2 text-sm text-slate-600">
          {busy ? "Working…" : !sheet ? "Upload an answer sheet to start. It stays on this computer until you press Clear all, upload another or restart KARMA."
            : sheet.status === "ready" ? `${sheet.pages.length} page(s) ready. Turn any page that is not upright, then press Run.`
            : sheet.status === "done" ? `Finished: ${answers.length} answer(s) found.${unchecked ? ` ${unchecked} page(s) turned since then: press Run again.` : ""}`
            : sheet.status === "cancelled" ? `Cancelled. ${unchecked} page(s) not fully checked.` : sheet.status === "failed" ? sheet.message : ""}
        </p>
        {sheet?.problems.map((p) => <p key={p} className="text-sm text-amber-800">{p}</p>)}
      </Card>

      {sheet && <div className="grid gap-3 lg:grid-cols-[minmax(0,2fr)_minmax(18rem,1fr)]">
        <Card title="Pages">
          <div className="h-[75vh]">
            <PageViewer key={sheet.id} pages={pages} regions={[]} activeQuestion={null} drawEnabled={false} onDrawn={() => undefined} onSelectRegion={() => undefined}
              goto={goto} thumbnails overlays={overlays} selectedOverlay={selected} onSelectOverlay={setSelected}
              onRotate={running || busy ? undefined : (p, d) => { setSelected(null); void act(() => api.testerTurn(p.page_no, d)); }} />
          </div>
        </Card>
        <div className="space-y-3">
          <Card title="Boxes to show">
            {(["answer", "evidence"] as const).map((k) => (
              <label key={k} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={show[k]} onChange={(e) => setShow({ ...show, [k]: e.target.checked })} /> {KINDS[k].name}
              </label>
            ))}
            <label className="mt-2 block text-sm">Hide boxes below {pct(least)} finding confidence
              <input type="range" min={0} max={1} step={0.05} value={least} onChange={(e) => setLeast(Number(e.target.value))} className="w-full" />
            </label>
          </Card>
          <Card title={`${subject}: answers found`}>
            <p className="mb-2 text-sm text-slate-600">Reading, question numbers and suggested marks for {subject} are not built yet. Finding confidence is the model&apos;s own score, not its accuracy.</p>
            {answers.length === 0 ? <p className="text-sm">{sheet.status === "done" ? "No answers were found. This does not mean the sheet is blank or worth 0." : "Nothing yet. Press Run."}</p>
              : <ul className="space-y-1">{answers.map((b) => (
                <li key={b.id}>
                  <button onClick={() => open(b)} aria-current={selected === b.id || boxes.find((x) => x.id === selected)?.answer === b.id}
                    className="w-full rounded border border-slate-200 px-2 py-1.5 text-left text-sm hover:bg-slate-50 aria-[current=true]:border-indigo-600 aria-[current=true]:bg-indigo-50">
                    <strong>Answer {number.get(b.id)}</strong> · page {b.page_no} · finding {pct(b.confidence)}
                    <span className="block text-xs text-slate-600">{boxes.filter((x) => x.answer === b.id).length} piece(s) of evidence{visible(b) ? "" : " · box hidden"}</span>
                  </button>
                </li>))}</ul>}
          </Card>
        </div>
      </div>}
    </div>
  );
}
