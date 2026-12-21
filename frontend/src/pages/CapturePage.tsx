import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type BookletState } from "../lib/api";
import { can, useAuth } from "../lib/auth";
import PageImage from "../components/PageImage";
import { DocMeta, sourceLabel } from "../components/Documents";
import { Button, Card, Chip, ErrorBanner, Notice, inputCls } from "../components/ui";

export default function CapturePage() {
  const id = Number(useParams().id);
  const { user } = useAuth();
  const nav = useNavigate();
  const [b, setB] = useState<BookletState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rescanPage, setRescanPage] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [file, setFile] = useState<File | null>(null);

  const refresh = useCallback(() => api.booklet(id).then(setB).catch((e) => setError(e.message)), [id]);
  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {                                  // follow background processing (real page counter)
    const st = b?.document?.status;
    if (st !== "queued" && st !== "processing") return;
    const t = setTimeout(refresh, 2500);
    return () => clearTimeout(t);
  }, [b, refresh]);
  const run = async (f: () => Promise<BookletState>) => { setError(null); try { setB(await f()); } catch (e) { setError((e as Error).message); } };

  if (!b) return <ErrorBanner error={error} />;
  const current = b.pages.filter((p) => p.current).sort((x, y) => x.page_no - y.page_no);
  const history = b.pages.filter((p) => !p.current);
  const issuesFor = (n: number) => b.discrepancies.filter((d) => d.page_no === n);
  const openReqs = (b.rescan_requests ?? []).filter((r) => r.status === "open");

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/" className="text-sm text-indigo-700">← Dashboard</Link>
        <h1 className="text-xl font-semibold">Student Answer Sheet <span className="font-mono">{b.booklet_id}</span></h1>
        <span className="text-sm text-slate-600">Roll no. <b>{b.roll_number || "—"}</b>
          {can(user, "capture") && <button className="ml-1 text-xs text-indigo-700 hover:underline" onClick={() => { const r = prompt("Roll number:", b.roll_number ?? ""); if (r !== null) run(() => api.setRollNumber(id, r.trim())); }}>edit</button>}</span>
        <Chip className={b.released ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"}>{b.released ? "Sent for evaluation" : "Page checks not complete"}</Chip>
        <div className="ml-auto flex gap-2">
          {!b.released && can(user, "release") && <Button onClick={() => run(() => api.release(id))}>{user?.role === "scanner" ? "Confirm quality & send to teacher" : "Confirm pages complete"}</Button>}
          {b.released && !b.marking_started && can(user, "mark") && <Button onClick={() => run(async () => { const r = await api.startMarking(id); nav(`/booklets/${id}/mark`); return r; })}>Start evaluation</Button>}
          {b.marking_started && can(user, "review_answers") && <Link to={`/booklets/${id}/mark`}><Button>Open evaluation</Button></Link>}
        </div>
      </div>
      <ErrorBanner error={error} onClose={() => setError(null)} />
      {b.demo && <Notice tone="warn">Demo booklet: synthetic material.</Notice>}
      {openReqs.length > 0 && <Notice tone="warn">Rescan requested: {openReqs.map((r) => `page ${r.page_no} (“${r.reason}”, by ${r.requested_by})`).join("; ")}. {can(user, "rescan") ? "Use “Rescan…” on that page." : "A scanner completes it; marks on the old page will need redoing."}</Notice>}
      {b.document && <Card title="Uploaded Student Answer Sheet file"><DocMeta doc={b.document} canProcess={can(user, "capture")} onProcessed={refresh} /></Card>}
      <Card title={`Reconciliation · ${current.length} of ${b.expected_pages} pages`}>
        {b.discrepancies.length === 0
          ? <Notice>All pages present, in order and verified. {b.released ? "" : "Release to send it for marking."}</Notice>
          : <ul className="space-y-1 text-sm">{b.discrepancies.map((d, i) => (
              <li key={i} className="flex items-center gap-2"><Chip className="bg-rose-100 text-rose-800">{d.kind.replace(/_/g, " ")}</Chip>{d.page_no ? `page ${d.page_no}: ` : ""}{d.detail}</li>
            ))}</ul>}
      </Card>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-6">
        {current.map((p) => (
          <div key={`${p.page_no}-${p.revision}`} className={`rounded-lg border bg-white p-2 ${issuesFor(p.page_no).length ? "border-rose-300" : "border-slate-200"}`}>
            <PageImage sha={p.view_sha ?? p.sha256} alt={`page ${p.page_no}`} className="w-full rounded border border-slate-100" />
            <p className="mt-1 text-[11px] text-slate-500" title={p.rotation_basis}>{p.processed ? `${p.rotation ? `rotated ${p.rotation}° (${p.rotation_basis})` : "upright"} · ${sourceLabel(p.text_source)}` : "not processed yet"}</p>
            <div className="mt-2 flex items-center justify-between text-xs">
              <span className="font-medium">Page {p.page_no} · rev {p.revision}</span>
              {b.confirmed_blanks.includes(p.page_no) && <Chip className="bg-slate-200 text-slate-700">blank confirmed</Chip>}
              {p.blank_suspected && !b.confirmed_blanks.includes(p.page_no) && <Chip className="bg-amber-100 text-amber-800">looks blank</Chip>}
            </div>
            {p.reason && <p className="mt-1 text-xs text-slate-500">Rescan: {p.reason}</p>}
            {(p.quality_flags ?? []).map((f) => <p key={f} className="mt-1 rounded bg-amber-50 px-1 text-[11px] text-amber-900">⚠ {f}</p>)}
            {openReqs.some((r) => r.page_no === p.page_no) && <p className="mt-1 rounded bg-rose-50 px-1 text-[11px] text-rose-800">rescan requested</p>}
            <div className="mt-2 flex flex-wrap gap-1">
              {p.blank_suspected && !b.confirmed_blanks.includes(p.page_no) && can(user, "confirm_blank") &&
                <Button tone="secondary" onClick={() => run(() => api.confirmBlankPage(id, p.page_no))}>Confirm blank</Button>}
              {can(user, "rescan") && <Button tone="ghost" onClick={() => { setRescanPage(p.page_no); setReason(openReqs.find((r) => r.page_no === p.page_no)?.reason ?? ""); setFile(null); }}>Rescan…</Button>}
              {can(user, "request_rescan") && !openReqs.some((r) => r.page_no === p.page_no) && <Button tone="ghost" onClick={() => { const r = prompt(`Why should page ${p.page_no} be rescanned?`); if (r && r.trim().length >= 3) run(async () => { await api.requestRescan(id, p.page_no, r.trim()); return api.booklet(id); }); }}>Request rescan</Button>}
              {can(user, "capture") && p.processed && <>
                <Button tone="ghost" title="Rotate the working copy left (the original scan is kept)" aria-label={`Rotate page ${p.page_no} left`} onClick={() => run(() => api.rotatePage(id, p.page_no, p.revision, 270))}>⟲</Button>
                <Button tone="ghost" title="Rotate the working copy right (the original scan is kept)" aria-label={`Rotate page ${p.page_no} right`} onClick={() => run(() => api.rotatePage(id, p.page_no, p.revision, 90))}>⟳</Button>
              </>}
            </div>
          </div>
        ))}
      </div>
      {rescanPage !== null && (
        <Card title={`Rescan page ${rescanPage}`} actions={<Button tone="secondary" onClick={() => setRescanPage(null)}>Cancel</Button>}>
          <Notice tone="warn">The new scan supersedes the old one (kept in history). Marks resting on the old image are invalidated and must be re-done.</Notice>
          <div className="mt-3 grid grid-cols-1 items-end gap-3 md:grid-cols-[2fr_2fr_auto]">
            <input className={inputCls} placeholder="Reason (required), e.g. page skewed" value={reason} onChange={(e) => setReason(e.target.value)} />
            <input className={inputCls} type="file" accept="application/pdf,image/png,image/jpeg,image/tiff" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            <Button disabled={reason.trim().length < 3 || !file} onClick={() => run(async () => { const r = await api.rescan(id, rescanPage, reason, file!); setRescanPage(null); return r; })}>Upload rescan</Button>
          </div>
        </Card>
      )}
      {history.length > 0 && (
        <Card title="Superseded or withdrawn scans (kept for audit)">
          <ul className="text-sm text-slate-600">{history.map((p) => <li key={`${p.page_no}-${p.revision}`}>Page {p.page_no} rev {p.revision} · {p.sha256.slice(0, 12)}…</li>)}</ul>
        </Card>
      )}
    </div>
  );
}
