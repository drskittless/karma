import { useEffect, useState } from "react";
import { api } from "../lib/api";

// Stored scans need the auth header, so they are fetched once and shown from an object URL.
const cache = new Map<string, Promise<string>>();
export function useFileUrl(sha: string | null | undefined): string | null {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!sha) { setUrl(null); return; }
    let live = true;
    if (!cache.has(sha)) cache.set(sha, api.fileUrl(sha));
    cache.get(sha)!.then((u) => live && setUrl(u)).catch(() => { cache.delete(sha); });
    return () => { live = false; };
  }, [sha]);
  return url;
}

export default function PageImage({ sha, alt, className = "" }: { sha: string; alt: string; className?: string }) {
  const url = useFileUrl(sha);
  return url ? <img src={url} alt={alt} className={className} draggable={false} /> : <div className={`animate-pulse bg-slate-200 ${className}`} style={{ aspectRatio: "1 / 1.414" }} />;
}
