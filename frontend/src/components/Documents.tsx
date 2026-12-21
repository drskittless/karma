import { useCallback, useEffect, useState } from "react";
import { api, type Doc, type DocPage } from "../lib/api";
import { useFileUrl } from "./PageImage";
import { Button, Chip } from "./ui";

const KIND_LABEL = { answer_booklet: "Answer booklet", question_paper: "Question paper", answer_key: "Answer key" };

// Status comes from the server's real page counter; nothing here estimates progress.
export function DocStatus({ doc }: { doc: Doc | null | undefined }) {
  if (!doc) return <Chip className="bg-slate-100 text-slate-600">not uploaded</Chip>;
  const cls = { queued: "bg-slate-100 text-slate-700", processing: "bg-sky-100 text-sky-800",
    processed: "bg-emerald-100 text-emerald-800", failed: "bg-rose-100 text-rose-800" }[doc.status];
  const text = doc.status === "processing" ? `processing ${doc.pages_done}/${doc.pages} pages`
    : doc.status === "processed" ? `processed · ${doc.pages_done} pages` : doc.status;
  return <Chip className={cls}><span title={doc.message}>{text}</span></Chip>;
}

export function useDocument(docId: string | null | undefined) {
  const [doc, setDoc] = useState<(Doc & { page_details: DocPage[] }) | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [polls, setPolls] = useState(0);              // a failed check is retried instead of stopping
  const load = useCallback(() => {
    if (!docId) { setDoc(null); return; }
    api.document(docId).then(setDoc).catch((e) => setError(e.message)).finally(() => setPolls((n) => n + 1));
  }, [docId]);
  useEffect(load, [load]);
  useEffect(() => {                                  // follow a running job until it finishes
    if (!doc || (doc.status !== "queued" && doc.status !== "processing")) return;
    const t = setTimeout(load, 2000);
    return () => clearTimeout(t);
  }, [doc, polls, load]);
  return { doc, error };
}

export function DocMeta({ doc, canProcess, onProcessed }: { doc: Doc; canProcess: boolean; onProcessed?: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="space-y-1 text-xs text-slate-600">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-slate-800">{KIND_LABEL[doc.kind]}</span>
        <DocStatus doc={doc} />
        <span className="font-mono" title={doc.doc_id}>doc {doc.doc_id.slice(0, 8)}…</span>
        <span className="font-mono" title={doc.sha256}>sha256 {doc.sha256.slice(0, 10)}…</span>
        <span>{doc.filename} · {(doc.size / 1024 / 1024).toFixed(1)} MB · {doc.pages} pages · by {doc.uploaded_by}</span>
        {canProcess && doc.status !== "processing" && doc.status !== "queued" &&
          <Button tone="ghost" className="!px-1.5 !py-0.5 text-xs" onClick={() => api.processDocument(doc.doc_id).then(onProcessed).catch((e) => setErr(e.message))}>Process again</Button>}
      </div>
      {doc.message && <p className={doc.status === "failed" ? "text-rose-700" : ""}>{doc.message}</p>}
      {err && <p className="text-rose-700">{err}</p>}
    </div>
  );
}

export function sourceLabel(src: string | null | undefined): string {
  if (!src) return "not processed yet";
  if (src === "pdf_text") return "PDF text layer";
  if (src === "none") return "no machine reading — transcribe manually";
  return `raw machine reading (${src.slice(6)}) — unconfirmed`;
}

// Page images of an uploaded reference document (answer key / question paper) with its extracted text.
export function DocumentPages({ docId, empty }: { docId: string | null | undefined; empty: string }) {
  const { doc, error } = useDocument(docId);
  const [idx, setIdx] = useState(0);
  const [showText, setShowText] = useState(false);
  const pages = doc?.page_details ?? [];
  const p = pages[Math.min(idx, Math.max(0, pages.length - 1))];
  const url = useFileUrl(p?.view_sha);
  if (!docId) return <p className="text-sm text-slate-500">{empty}</p>;
  if (error) return <p className="text-sm text-rose-700">{error}</p>;
  if (!doc) return <p className="text-sm text-slate-500">Loading…</p>;
  return (
    <div className="flex h-full flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1 text-xs">
        <DocStatus doc={doc} />
        {pages.length > 0 && <>
          <Button tone="secondary" className="!px-2 !py-0.5" disabled={idx === 0} onClick={() => setIdx(idx - 1)} aria-label="Previous reference page">‹</Button>
          <select aria-label="Reference page" className="rounded border border-slate-300 px-1 py-0.5" value={idx} onChange={(e) => setIdx(Number(e.target.value))}>
            {pages.map((x, i) => <option key={x.page_no} value={i}>Page {x.page_no}</option>)}
          </select>
          <Button tone="secondary" className="!px-2 !py-0.5" disabled={idx >= pages.length - 1} onClick={() => setIdx(idx + 1)} aria-label="Next reference page">›</Button>
          <Button tone={showText ? "primary" : "secondary"} className="!px-2 !py-0.5" onClick={() => setShowText(!showText)}>{showText ? "Show page" : "Show text"}</Button>
        </>}
      </div>
      {pages.length === 0 && <p className="text-sm text-slate-500">{doc.status === "failed" ? doc.message : "Pages appear when processing finishes."}</p>}
      {p && (showText
        ? <div className="min-h-0 flex-1 overflow-auto rounded border border-slate-200 p-2">
            <p className="mb-1 text-xs text-slate-500">Source: {sourceLabel(p.text_source)}</p>
            <pre className="whitespace-pre-wrap text-xs text-slate-800">{p.text || "(no text on this page)"}</pre>
          </div>
        : <div className="min-h-0 flex-1 overflow-auto rounded border border-slate-200 bg-slate-100">
            {url ? <img src={url} alt={`Reference page ${p.page_no}`} className="block w-full" /> : <div className="aspect-[1/1.414] animate-pulse bg-slate-200" />}
          </div>)}
    </div>
  );
}
