import { useEffect, useRef } from "react";
import { useFileUrl } from "./PageImage";

// Crops the answer area (page fractions) out of the oriented page image. The full page stays one click away.
export default function Snippet({ sha, box, maxHeight = 260 }: { sha: string; box: [number, number, number, number]; maxHeight?: number }) {
  const url = useFileUrl(sha);
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (!url || !ref.current) return;
    const img = new Image();
    img.onload = () => {
      const c = ref.current;
      if (!c) return;
      const [x, y, w, h] = box;
      const sw = img.naturalWidth * w, sh = img.naturalHeight * h;
      c.width = Math.round(sw); c.height = Math.round(sh);
      c.getContext("2d")?.drawImage(img, img.naturalWidth * x, img.naturalHeight * y, sw, sh, 0, 0, sw, sh);
    };
    img.src = url;
  }, [url, box]);
  return <canvas ref={ref} aria-label="answer snippet" className="w-full rounded border border-slate-300 bg-white object-contain" style={{ maxHeight }} />;
}
