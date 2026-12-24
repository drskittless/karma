import { useEffect, useState } from "react";
import { api } from "../lib/api";

// Stored scans need the auth header, so they are fetched once and shown from an object URL.
const cache = new Map<string, Promise<string>>();
// Drop images whose files were deleted on the server, so no copy stays in this tab.
export function forgetFiles(prefix: string): void {
  for (const [key, url] of cache) if (key.startsWith(prefix)) { cache.delete(key); url.then(URL.revokeObjectURL).catch(() => undefined); }
}

export function useFileUrl(sha: string | null | undefined): string | null {
  const [loaded, setLoaded] = useState<{ sha: string; url: string } | null>(null);
  useEffect(() => {
    if (!sha) return;
    let live = true;
    if (!cache.has(sha)) cache.set(sha, api.fileUrl(sha));
    cache.get(sha)!.then((url) => live && setLoaded({ sha, url })).catch(() => { cache.delete(sha); });
    return () => { live = false; };
  }, [sha]);
  return loaded && loaded.sha === sha ? loaded.url : null;   // never the previous image under a new sha
}

export default function PageImage({ sha, alt, className = "" }: { sha: string; alt: string; className?: string }) {
  const url = useFileUrl(sha);
  return url ? <img src={url} alt={alt} className={className} draggable={false} /> : <div className={`animate-pulse bg-slate-200 ${className}`} style={{ aspectRatio: "1 / 1.414" }} />;
}
