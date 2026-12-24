import { useEffect, useRef, useState, type PointerEvent } from "react";
import type { Page, Region, Suggestion } from "../lib/api";
import PageImage, { useFileUrl } from "./PageImage";
import { Button } from "./ui";

export interface DrawnBox { x: number; y: number; w: number; h: number }
// A box to show on a page (fractions of the page). Labels sit outside the box, so they never cover the writing in it. `label` is always visible, so colour is never the only sign.
export interface Overlay { id: string; page_no: number; box: [number, number, number, number]; label: string; detail: string; className: string; labelClassName: string; labelBelow?: boolean }

// Full-page viewer with zoom and a drawing layer. Regions are stored as fractions of the page, so they stay
// correct at any zoom level and render resolution.
export default function PageViewer({ pages, regions, activeQuestion, drawEnabled, onDrawn, onSelectRegion, suggestions = [], onSelectSuggestion, onPageChange, goto, onRotate, thumbnails = false, overlays = [], selectedOverlay, onSelectOverlay }: {
  pages: Page[]; regions: Region[]; activeQuestion: string | null; drawEnabled: boolean;
  onDrawn: (page: Page, box: DrawnBox) => void; onSelectRegion: (r: Region) => void;
  suggestions?: Suggestion[]; onSelectSuggestion?: (s: Suggestion) => void; onPageChange?: (p: Page) => void; goto?: number | null;
  onRotate?: (p: Page, degrees: number) => void; thumbnails?: boolean;
  overlays?: Overlay[]; selectedOverlay?: string | null; onSelectOverlay?: (id: string) => void;
}) {
  const [idx, setIdx] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [drag, setDrag] = useState<{ x0: number; y0: number; x1: number; y1: number; on: string } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const page = pages[Math.min(idx, pages.length - 1)];
  // the orientation-corrected working copy when processing rotated the scan (regions use the same frame)
  const url = useFileUrl(page?.view_sha ?? page?.sha256);
  const shown = `${page?.page_no}:${page?.revision}:${page?.view_sha ?? page?.sha256}`;   // a drag holds only on this
  useEffect(() => { if (page) onPageChange?.(page); }, [page?.page_no, page?.revision]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (goto != null) { const i = pages.findIndex((p) => p.page_no === goto); if (i >= 0) setIdx(i); } }, [goto]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!page) return <p className="text-sm text-slate-500">No pages.</p>;

  const rel = (e: PointerEvent) => {
    const r = box.current!.getBoundingClientRect();
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
  };
  const down = (e: PointerEvent) => { if (!drawEnabled || !url) return; const p = rel(e); setDrag({ x0: p.x, y0: p.y, x1: p.x, y1: p.y, on: shown }); (e.target as Element).setPointerCapture(e.pointerId); };
  const move = (e: PointerEvent) => { if (drag?.on === shown) { const p = rel(e); setDrag({ ...drag, x1: p.x, y1: p.y }); } };
  const up = () => {
    if (!drag) return;
    const b = { x: Math.min(drag.x0, drag.x1), y: Math.min(drag.y0, drag.y1), w: Math.abs(drag.x1 - drag.x0), h: Math.abs(drag.y1 - drag.y0) };
    setDrag(null);
    if (drag.on === shown && b.w > 0.02 && b.h > 0.01) onDrawn(page, b);
  };
  const onPage = regions.filter((r) => r.page_no === page.page_no && !r.removed);
  const sugOnPage = suggestions.filter((s) => s.page_no === page.page_no && s.revision === page.revision && s.status === "open");

  return (
    <div className="flex h-full flex-col">
      <div className="mb-2 flex flex-wrap items-center gap-1 text-sm">
        <Button tone="secondary" disabled={idx === 0} onClick={() => setIdx(idx - 1)} aria-label="Previous page">‹</Button>
        <select className="rounded border border-slate-300 px-1 py-1 text-sm" value={idx} onChange={(e) => setIdx(Number(e.target.value))} aria-label="Page">
          {pages.map((p, i) => <option key={p.page_no} value={i}>Page {p.page_no} (rev {p.revision})</option>)}
        </select>
        <Button tone="secondary" disabled={idx >= pages.length - 1} onClick={() => setIdx(idx + 1)} aria-label="Next page">›</Button>
        <span className="mx-2 h-5 w-px bg-slate-300" />
        <Button tone="secondary" onClick={() => setZoom(Math.max(0.5, zoom - 0.25))} aria-label="Zoom out">−</Button>
        <span className="w-12 text-center">{Math.round(zoom * 100)}%</span>
        <Button tone="secondary" onClick={() => setZoom(Math.min(4, zoom + 0.25))} aria-label="Zoom in">+</Button>
        {onRotate && <>
          <span className="mx-2 h-5 w-px bg-slate-300" />
          <Button tone="secondary" onClick={() => onRotate(page, 270)} aria-label="Rotate left" title="Rotate the working copy left (only before answer regions are drawn on this page)">⟲</Button>
          <Button tone="secondary" onClick={() => onRotate(page, 90)} aria-label="Rotate right" title="Rotate the working copy right (only before answer regions are drawn on this page)">⟳</Button>
        </>}
        {drawEnabled && <span className="ml-2 text-xs text-indigo-700">{url ? `Drag on the page to mark the answer region for ${activeQuestion}` : "Loading the page image…"}</span>}
      </div>
      <div className="min-h-0 flex-1 overflow-auto rounded border border-slate-200 bg-slate-100">
        <div ref={box} className={`relative select-none ${drawEnabled ? "cursor-crosshair" : ""}`} style={{ width: `${zoom * 100}%` }}
          onPointerDown={down} onPointerMove={move} onPointerUp={up}>
          {url ? <img src={url} alt={`Page ${page.page_no}`} className="block w-full" draggable={false} /> : <div className="aspect-[1/1.414] animate-pulse bg-slate-200" />}
          {onPage.map((r) => (
            <button key={r.id} onPointerDown={(e) => e.stopPropagation()} onClick={() => onSelectRegion(r)}
              title={`${r.question_id} option ${r.option_id}${r.stale ? " (old scan)" : ""}`}
              className={`absolute border-2 text-left ${r.stale ? "border-rose-500 bg-rose-500/10" : r.question_id === activeQuestion ? "border-indigo-600 bg-indigo-500/15" : "border-emerald-600/70 bg-emerald-500/5"}`}
              style={{ left: `${r.box[0] * 100}%`, top: `${r.box[1] * 100}%`, width: `${r.box[2] * 100}%`, height: `${r.box[3] * 100}%` }}>
              <span className="absolute -top-5 left-0 rounded bg-indigo-700 px-1 text-xs text-white">{r.question_id}{r.option_id !== "A" ? ` (${r.option_id})` : ""}</span>
            </button>
          ))}
          {sugOnPage.map((s) => (
            <button key={`s${s.id}`} onPointerDown={(e) => e.stopPropagation()} onClick={() => onSelectSuggestion?.(s)}
              title={`Suggested from the reading "${s.evidence}" — click to accept or dismiss`}
              className="absolute border-2 border-dashed border-amber-500 bg-amber-300/10 text-left"
              style={{ left: `${s.box[0] * 100}%`, top: `${s.box[1] * 100}%`, width: `${s.box[2] * 100}%`, height: `${s.box[3] * 100}%` }}>
              <span className="absolute right-0 top-0 rounded bg-amber-500 px-1 text-xs text-white">{s.question_id}? suggested</span>
            </button>
          ))}
          {url && overlays.filter((o) => o.page_no === page.page_no).map((o) => (
            <button key={o.id} onPointerDown={(e) => e.stopPropagation()} onClick={() => onSelectOverlay?.(o.id)}
              title={o.detail} aria-label={`${o.label}. ${o.detail}`} aria-pressed={o.id === selectedOverlay}
              className={`group absolute border-2 text-left focus:z-10 focus:outline-none focus:ring-2 focus:ring-indigo-400 hover:z-10 ${o.className} ${o.id === selectedOverlay ? "ring-4 ring-indigo-400" : ""}`}
              style={{ left: `${o.box[0] * 100}%`, top: `${o.box[1] * 100}%`, width: `${o.box[2] * 100}%`, height: `${o.box[3] * 100}%` }}>
              <span className={`pointer-events-none absolute left-0 whitespace-nowrap px-1 text-[11px] leading-4 text-white ${o.labelBelow ? "top-full" : o.box[1] < 0.02 ? "top-0" : "bottom-full"} ${o.labelClassName}`}>
                {o.label}<span className="hidden group-hover:inline group-focus:inline"> · {o.detail}</span>
              </span>
            </button>
          ))}
          {drag?.on === shown && <div className="pointer-events-none absolute border-2 border-dashed border-indigo-700 bg-indigo-400/20"
            style={{ left: `${Math.min(drag.x0, drag.x1) * 100}%`, top: `${Math.min(drag.y0, drag.y1) * 100}%`, width: `${Math.abs(drag.x1 - drag.x0) * 100}%`, height: `${Math.abs(drag.y1 - drag.y0) * 100}%` }} />}
        </div>
      </div>
      {thumbnails && (
        <div className="mt-2 flex gap-1 overflow-x-auto pb-1" aria-label="Page thumbnails">
          {pages.map((p, i) => {
            const n = regions.filter((r) => r.page_no === p.page_no && !r.removed).length;
            return (
              <button key={`${p.page_no}-${p.revision}`} onClick={() => setIdx(i)} title={`Page ${p.page_no}${n ? ` · ${n} answer region(s)` : ""}`}
                className={`relative w-12 shrink-0 rounded border ${i === idx ? "border-indigo-600 ring-2 ring-indigo-200" : "border-slate-200"}`}>
                <PageImage sha={p.view_sha ?? p.sha256} alt={`thumbnail ${p.page_no}`} className="w-full rounded" />
                <span className="absolute bottom-0 left-0 rounded-tr bg-white/90 px-0.5 text-[10px]">{p.page_no}{n ? "•" : ""}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
