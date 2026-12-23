import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type Page, type Suggestion, type Workspace } from "../lib/api";
import { DocumentPages, sourceLabel, useDocument } from "../components/Documents";
import { can, useAuth } from "../lib/auth";
import { marks, STATE_STYLE, stepMarks } from "../lib/format";
import EvaluationPanel, { type Drafts } from "../components/EvaluationPanel";
import PageViewer, { type DrawnBox } from "../components/PageViewer";
import { Button, ErrorBanner } from "../components/ui";

export default function MarkingPage() {
  const id = Number(useParams().id);
  const { user } = useAuth();
  const nav = useNavigate();
  const [ws, setWs] = useState<Workspace | null>(null);
  const [qid, setQid] = useState<string | null>(null);
  const [optionForDraw, setOptionForDraw] = useState<string>("A");
  const [draw, setDraw] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hwr, setHwr] = useState(false);
  const [tab, setTab] = useState<"scheme" | "key" | "qp">("scheme");
  const [sugs, setSugs] = useState<Suggestion[]>([]);
  const [sel, setSel] = useState<Suggestion | null>(null);
  const [curPage, setCurPage] = useState<Page | null>(null);
  const [showReading, setShowReading] = useState(false);
  const [goto, setGoto] = useState<number | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [help, setHelp] = useState(false);
  const [referredOnly, setReferredOnly] = useState(false);
  const [held, setHeld] = useState<{ booklet: number; qid: string } | null>(null);
  const referralFilter = useRef<HTMLInputElement>(null);
  const keyRef = useRef<(e: KeyboardEvent) => void>(() => {});
  const drafts = useRef<Drafts>(new Map()); // unconfirmed transcriptions by region id
  const version = useRef(0);   // bumped when a load or action starts or shows state: a poll it overtook is dropped
  const show = useCallback((w: Workspace) => { version.current++; setWs(w); }, []);

  const load = useCallback(async () => {
    version.current++;
    try {
      const w = await api.workspace(id);
      show(w);
      setQid((cur) => cur ?? w.scheme.questions[0]?.id ?? null);
      setSugs(await api.suggestions(id));
    } catch (e) { setError((e as Error).message); }
  }, [id, show]);
  const booklet = useDocument(ws?.booklet.document?.doc_id);
  useEffect(() => { load(); api.health().then((h) => setHwr(h.machine_reading !== "off")).catch(() => {}); }, [load]);

  const act = async (f: () => Promise<Workspace>) => {
    setError(null);
    version.current++;
    try { show(await f()); setSaved(new Date().toLocaleTimeString()); setSugs(await api.suggestions(id)); }
    catch (e) {
      const err = e as Error & { status?: number };
      setError(err.status === 409 ? `${err.message} — reloaded the latest version.` : err.message);
      await load();
    }
  };

  const polling = !!ws?.automation.marking.length;   // follow background auto-marking until nothing is left
  useEffect(() => {
    if (!polling) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      const seen = version.current;
      try {
        const w = await api.workspace(id);
        if (!stopped && seen === version.current) setWs((cur) => (JSON.stringify(cur) === JSON.stringify(w) ? cur : w));
      } catch { /* try again next time; the teacher's own errors stay on screen */ }
      if (!stopped) timer = setTimeout(poll, 2000);
    };
    timer = setTimeout(poll, 2000);
    return () => { stopped = true; clearTimeout(timer); };
  }, [id, polling]);

  useEffect(() => {                                  // keyboard shortcuts (ignored while typing)
    const h = (e: KeyboardEvent) => keyRef.current(e);
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  if (!ws || !qid) return <ErrorBanner error={error} />;
  const reading = curPage && booklet.doc?.page_details.find((p) => p.page_no === curPage.page_no && p.revision === curPage.revision);
  const qs = ws.scheme.questions;
  const referred = qs.filter((x) => ws.result.questions[x.id].state === "referred");
  // "Referred only" holds the open question after its flag clears, until the teacher moves on.
  const queue = referredOnly ? qs.filter((x) => referred.includes(x) || (held?.booklet === ws.booklet.id && held.qid === x.id)) : qs;
  const inQueue = (item: { question_id: string }) => queue.some((x) => x.id === item.question_id);
  const openSugs = sugs.filter((s) => s.status === "open" && (!referredOnly || inQueue(s)));
  const q = queue.find((x) => x.id === qid) ?? queue[0] ?? qs[0];
  if (referredOnly && referred.includes(q) && (held?.booklet !== ws.booklet.id || held.qid !== q.id)) {
    setHeld({ booklet: ws.booklet.id, qid: q.id });
    setQid(q.id);
    if (q.id !== qid) setOptionForDraw(q.options[0].id);
  }
  const pages: Page[] = ws.booklet.pages.filter((p) => p.current).sort((a, b) => a.page_no - b.page_no);
  const canMark = can(user, "mark");
  const qi = queue.indexOf(q);
  const selectQuestion = (questionId: string, optionId?: string) => {
    setQid(questionId);
    setOptionForDraw(optionId ?? qs.find((x) => x.id === questionId)?.options[0].id ?? "");
    setDraw(false);
    setSel(null);
  };
  const go = (d: number) => { const n = queue[qi + d]; if (n) selectQuestion(n.id); };
  const drawOption = q.id === qid ? optionForDraw : q.options[0].id;
  const states = Object.values(ws.result.questions);
  const done = states.filter((r) => ["marked", "confirmed_blank", "excluded_by_choice"].includes(r.state)).length;
  const marked = states.filter((r) => r.state === "marked");
  const auto = ws.automation.questions;
  const isFullyAuto = (x: typeof q) => ws.result.questions[x.id].state === "marked" && !!auto[x.id]
    && auto[x.id].steps.length === x.options.find((opt) => opt.id === ws.result.questions[x.id].option_id)?.steps.length;
  const fullyAuto = qs.filter(isFullyAuto).length;
  const mixed = marked.filter((r) => auto[r.question_id]).length - fullyAuto;
  const evidence = auto[q.id];
  const { service_ms, timed_runs } = ws.automation;
  const seconds = service_ms === null ? null : Number((service_ms / 1000).toPrecision(3));
  const computeTime = service_ms === null || seconds === null ? "Unavailable" : seconds < 0.001 ? "under 0.001 s" : seconds < 60 ? `${seconds} s`
    : `${Math.floor(Math.round(service_ms / 1000) / 60)} min ${Math.round(service_ms / 1000) % 60} s`;
  const pct = qs.length ? Math.round((done / qs.length) * 100) : 0;
  const nextStep = (d: "award" | "no_award") => {
    const r = ws.result.questions[q.id];
    if (r.state === "referred") return;
    const opt = q.options.find((o) => o.id === (r.option_id ?? ws.attempted[q.id]?.[0] ?? q.options[0].id)) ?? q.options[0];
    const s = opt.steps.find((st) => !ws.marks.some((m) => m.question_id === q.id && m.option_id === opt.id && m.step_id === st.id));
    if (!s) return;
    act(() => api.decide(id, { question_id: q.id, option_id: opt.id, step_id: s.id, decision: d, expected_revision: ws.revisions[q.id] }));
  };
  const requestRescan = async () => {
    if (!curPage) return;
    const reason = prompt(`Why should page ${curPage.page_no} be rescanned? Marks resting on it will need redoing after the rescan.`);
    if (!reason || reason.trim().length < 3) return;
    try { await api.requestRescan(id, curPage.page_no, reason.trim()); await load(); setSaved(`rescan of page ${curPage.page_no} requested`); }
    catch (e) { setError((e as Error).message); }
  };
  keyRef.current = (e: KeyboardEvent) => {
    const el = e.target as HTMLInputElement;
    const tag = el?.tagName;
    if ((tag === "INPUT" && el.type !== "checkbox") || tag === "TEXTAREA" || tag === "SELECT" || e.ctrlKey || e.metaKey || e.altKey) return;
    if (queue.length === 0) return;
    if (e.key === "n" || e.key === "]") go(1);
    else if (e.key === "p" || e.key === "[") go(-1);
    else if (canMark && e.key === "a") nextStep("award");
    else if (canMark && e.key === "x") nextStep("no_award");
    else if (canMark && e.key === "d") setDraw((v) => !v);
    else if (e.key === "?") setHelp((v) => !v);
  };

  const drawn = (page: Page, b: DrawnBox) => {
    setDraw(false);
    act(() => api.addRegion(id, { page_no: page.page_no, revision: page.revision, view_sha: page.view_sha ?? page.sha256, ...b, question_id: q.id, option_id: drawOption, expected_revision: ws.revisions[q.id] }));
  };
  const signoff = async () => {
    if (!confirm("Finalise and submit this evaluation? The server recalculates the total from your decisions; the administrator then publishes it.")) return;
    setError(null);
    try { await api.signoff(id, ws.result); nav(`/booklets/${id}/report`); }
    catch (e) { setError((e as Error).message); await load(); }
  };

  return (
    <div className="flex flex-col gap-2 xl:h-[calc(100vh-7rem)] xl:min-h-[720px]">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/" className="text-sm text-indigo-700">← Dashboard</Link>
        <h1 className="text-lg font-semibold">Evaluating <span className="font-mono">{ws.booklet.booklet_id}</span></h1>
        <span className="text-xs text-slate-500">Scheme {ws.result.scheme_version} · {ws.scheme_fingerprint.slice(0, 10)}…{ws.booklet.document ? ` · booklet doc ${ws.booklet.document.doc_id.slice(0, 8)}…` : ""}</span>
        {ws.booklet.demo && <span className="rounded bg-fuchsia-100 px-1.5 text-xs font-semibold text-fuchsia-800">DEMO</span>}
        {ws.booklet.roll_number && <span className="text-xs text-slate-600">Roll no. <b>{ws.booklet.roll_number}</b></span>}
        <span className="ml-auto text-xs text-emerald-700" aria-live="polite">{saved ? `Saved ✓ ${saved}` : "Every decision is saved as you make it"}</span>
        <button className="text-xs text-indigo-700 hover:underline" onClick={() => setHelp(!help)}>Shortcuts (?)</button>
        <Link to={`/booklets/${id}/capture`} className="text-sm text-indigo-700">Pages & rescans</Link>
      </div>
      <div className="rounded-lg border border-slate-200 bg-white px-3 py-2" data-testid="progress">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-700">
          <span>Questions <b>{qs.length}</b></span><span>Evaluated <b>{done}</b></span><span>Pending <b>{qs.length - done - referred.length}</b></span>
          <label className="inline-flex items-center gap-1.5 font-medium text-slate-800">
            <input ref={referralFilter} type="checkbox" checked={referredOnly} onChange={(e) => {
              setReferredOnly(e.target.checked);
              setHeld(null);
              setDraw(false);
              setSel(null);
              setTab("scheme");
            }} />
            Referred only ({referred.length})
          </label>
          <span>Current total <b>{ws.result.total}</b> / {ws.result.max_total}</span>
          <span>Status <b>{ws.result.unresolved.length ? "in progress" : "ready to finalise"}</b></span>
          <span className="ml-auto flex gap-1">
            <Button tone="secondary" disabled={qi <= 0} onClick={() => go(-1)}>‹ Previous</Button>
            <Button tone="secondary" disabled={qi < 0 || qi >= queue.length - 1} onClick={() => go(1)}>Save & next ›</Button>
            {can(user, "request_rescan") && <Button tone="ghost" disabled={!queue.length} onClick={requestRescan} title="Ask the scanner to rescan the page shown on the left">Request rescan of this page</Button>}
          </span>
        </div>
        <div className="mt-1 h-1.5 overflow-hidden rounded bg-slate-200"><div className="h-full bg-emerald-600" style={{ width: `${pct}%` }} /></div>
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-700" aria-label="Booklet auto-mark summary">
          <span>Fully AI-marked <b>{fullyAuto} of {qs.length} questions</b></span>
          <span>Mixed AI and teacher <b>{mixed}</b></span>
          <span>Teacher-marked <b>{marked.length - fullyAuto - mixed}</b></span>
          <span>Recorded auto-mark compute <b>{service_ms === null ? computeTime : `${computeTime} · ${timed_runs} run${timed_runs === 1 ? "" : "s"}`}</b></span>
        </div>
        {help && <p className="mt-1 text-xs text-slate-600">Keys: <b>N</b> or <b>]</b> next question · <b>P</b> or <b>[</b> previous · <b>A</b> award next undecided step · <b>X</b> no award for next undecided step · <b>D</b> draw answer region · <b>?</b> show/hide. Keys are ignored while you type.</p>}
      </div>
      <ErrorBanner error={error} onClose={() => setError(null)} />
      {queue.length === 0 ? (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-4 text-sm">
          <p role="status">No questions are currently referred.</p>
          <Button tone="secondary" onClick={() => { setReferredOnly(false); referralFilter.current?.focus(); }}>Show all questions</Button>
        </div>
      ) : <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,0.9fr)_minmax(0,1fr)]">
        {/* Left: student answer booklet */}
        <section className="flex h-[85vh] min-h-[520px] flex-col xl:h-auto xl:min-h-0 rounded-lg border border-slate-200 bg-white p-3">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-sm font-semibold">Student Answer Sheet</h2>
            {canMark && (
              <div className="flex items-center gap-2 text-xs">
                {q.options.length > 1 && (
                  <select aria-label="Option for region" className="rounded border border-slate-300 px-1 py-0.5" value={drawOption} onChange={(e) => { setQid(q.id); setOptionForDraw(e.target.value); }}>
                    {q.options.map((o) => <option key={o.id} value={o.id}>option {o.id}</option>)}
                  </select>
                )}
                <Button tone={draw ? "primary" : "secondary"} onClick={() => setDraw(!draw)}>{draw ? "Cancel drawing" : `Mark region for ${q.id}`}</Button>
              </div>
            )}
          </div>
          <div className="min-h-0 flex-1">
            <PageViewer pages={pages} regions={referredOnly ? ws.regions.filter(inQueue) : ws.regions} activeQuestion={q.id} drawEnabled={draw} onDrawn={drawn}
              onSelectRegion={(r) => selectQuestion(r.question_id, r.option_id)}
              suggestions={referredOnly ? sugs.filter(inQueue) : sugs}
              onSelectSuggestion={(s) => { selectQuestion(s.question_id); setSel(s); }} onPageChange={setCurPage} goto={goto} thumbnails
              onRotate={canMark ? async (p, deg) => { try { await api.rotatePage(id, p.page_no, p.revision, deg); await load(); } catch (e) { setError((e as Error).message); } } : undefined} />
          </div>
          {sel && canMark && (
            <div className="mt-2 flex flex-wrap items-center gap-2 rounded border border-amber-300 bg-amber-50 p-2 text-xs">
              <span>Suggested region for <b>{sel.question_id}</b> on page {sel.page_no}, from the raw reading “{sel.evidence}”. Check it covers the whole answer.</span>
              <Button tone="success" onClick={() => { const s = sel; setSel(null); act(() => api.acceptSuggestion(s.id, ws.scheme.questions.find((x) => x.id === s.question_id)?.options[0].id ?? "A", ws.revisions[s.question_id])); }}>Accept as answer region</Button>
              <Button tone="secondary" onClick={async () => { const s = sel; setSel(null); try { await api.dismissSuggestion(s.id); setSugs(await api.suggestions(id)); } catch (e) { setError((e as Error).message); } }}>Dismiss</Button>
              <Button tone="ghost" onClick={() => setSel(null)}>Close</Button>
            </div>
          )}
          <div className="mt-2 text-xs text-slate-600">
            <div className="flex flex-wrap items-center gap-2">
              {booklet.doc && booklet.doc.status !== "processed" && <span className="text-sky-700">Processing booklet: {booklet.doc.pages_done}/{booklet.doc.pages} pages…</span>}
              {openSugs.length > 0 && <span>{openSugs.length} suggested region(s) on pages {[...new Set(openSugs.map((s) => s.page_no))].map((n) => <button key={n} className="mx-0.5 text-indigo-700 underline" onClick={() => setGoto(n)}>{n}</button>)}</span>}
              <button className="ml-auto text-indigo-700 hover:underline" onClick={() => setShowReading(!showReading)}>{showReading ? "Hide" : "Show"} raw page reading</button>
            </div>
            {showReading && (
              <div className="mt-1 max-h-40 overflow-auto rounded border border-slate-200 bg-slate-50 p-2">
                <p className="mb-1 text-slate-500">{reading ? `${sourceLabel(reading.text_source)}${reading.rotation ? ` · page rotated ${reading.rotation}° (${reading.rotation_basis})` : ""} · ${reading.seconds}s` : "This page has not been processed yet."}</p>
                <pre className="whitespace-pre-wrap">{reading?.text || "(no text read)"}</pre>
              </div>
            )}
          </div>
        </section>

        {/* Middle: official answer — signed scheme steps, answer key PDF, question paper */}
        <section className="flex h-[75vh] min-h-[480px] flex-col xl:h-auto xl:min-h-0 rounded-lg border border-slate-200 bg-white p-3">
          <div className="mb-2 flex gap-1 text-sm" role="tablist">
            {([["scheme", "Question & marking scheme"], ["key", "Official Answer Key"], ["qp", "Question paper"]] as const).map(([k, label]) => (
              <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                className={`rounded px-2 py-1 font-semibold ${tab === k ? "bg-indigo-700 text-white" : "text-slate-700 hover:bg-slate-100"}`}>{label}</button>
            ))}
          </div>
          {tab === "key" && <div className="min-h-0 flex-1"><DocumentPages docId={ws.reference_documents?.answer_key?.doc_id} empty="No Official Answer Key uploaded for this exam. The administrator uploads it from the exam setup page." /></div>}
          {tab === "qp" && <div className="min-h-0 flex-1"><DocumentPages docId={ws.reference_documents?.question_paper?.doc_id} empty="No question paper uploaded for this exam." /></div>}
          {tab === "scheme" && <>
          <div className="mb-3 flex flex-wrap gap-1">
            {queue.map((x) => {
              const st = ws.result.questions[x.id].state;
              const marking = ws.automation.marking.includes(x.id);
              return <button key={x.id} aria-current={x.id === q.id ? "true" : undefined} aria-label={marking ? `${x.id}, marking` : undefined} onClick={() => selectQuestion(x.id)}
                className={`rounded border px-2 py-1 text-xs font-medium ${x.id === q.id ? "border-indigo-600 ring-2 ring-indigo-200" : "border-slate-200"} ${STATE_STYLE[st]}`}>{x.id}{marking ? " …" : ""}</button>;
            })}
          </div>
          <div className="min-h-0 flex-1 space-y-3 overflow-auto text-sm">
            <div>
              <p className="font-medium">{q.id}{q.section ? ` · Section ${q.section}` : ""}</p>
              <p className="text-slate-600">{q.title}</p>
              <p className="text-xs text-slate-500">Maximum {marks(ws.result.questions[q.id].max_marks)} · {q.choice_rule === "single" ? "single answer" : q.choice_rule === "refer" ? "OR: refer if both attempted" : "OR: first attempted"}</p>
            </div>
            {q.options.map((o) => (
              <div key={o.id} className="rounded border border-slate-200 p-2">
                {q.options.length > 1 && <p className="mb-1 text-xs font-semibold text-slate-500">{o.id === q.options[0].id ? "" : "OR "}Option {o.id}</p>}
                <ol className="space-y-1">
                  {o.steps.map((s) => (
                    <li key={s.id} className="flex justify-between gap-2">
                      <span><span className="font-mono text-xs text-slate-500">{s.id}</span> {s.description}</span>
                      <span className="shrink-0 font-medium">{stepMarks(s, ws.scheme.tick)}</span>
                    </li>
                  ))}
                </ol>
              </div>
            ))}
            <p className="text-xs text-slate-500">Source: {ws.scheme.source || "—"}</p>
          </div>
          </>}
        </section>

        {/* Right: evaluation */}
        <section className="max-h-[85vh] min-h-[480px] overflow-auto xl:max-h-none xl:min-h-0 rounded-lg border border-slate-200 bg-slate-50 p-3">
          {ws.automation.marking.includes(q.id) && <p role="status" className="mb-3 rounded-lg border border-indigo-200 bg-indigo-50 p-2 text-sm text-indigo-950">Marking… you can still mark it yourself.</p>}
          {evidence && (
            <details key={q.id} className="mb-3 rounded-lg border border-indigo-200 bg-indigo-50 p-2 text-sm text-indigo-950">
              <summary className="cursor-pointer font-semibold">{isFullyAuto(q) ? "AI-marked" : ws.result.questions[q.id].state === "marked" ? "AI decisions on some steps" : "AI decisions"}</summary>
              <p className="mt-2 break-words">{evidence.reason}</p>
              <ul className="mt-2 space-y-1">
                {evidence.steps.map((step) => (
                  <li key={step.step_id} className="break-words"><b>{step.step_id} · {marks(step.awarded)} marks</b> · {step.evidence || "No evidence text recorded"}</li>
                ))}
              </ul>
            </details>
          )}
          <EvaluationPanel ws={ws} question={q} canMark={canMark} canAdjudicate={can(user, "adjudicate")} canRead={hwr} canAi={can(user, "initiate_ai")} onAct={act} onSignoff={signoff} drafts={drafts.current} />
        </section>
      </div>}
    </div>
  );
}
