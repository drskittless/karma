import { useEffect, useState } from "react";
import { api, type AuditEntry } from "../lib/api";
import { Button, Card, Chip, ErrorBanner, inputCls } from "../components/ui";

export default function AuditPage() {
  const [data, setData] = useState<{ verified: boolean; count: number; entries: AuditEntry[] } | null>(null);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const load = (b?: string) => api.audit(b || undefined).then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  return (
    <Card title="Audit log (append-only, hash-chained)" actions={data && <Chip className={data.verified ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"}>{data.verified ? `Chain verified · ${data.count} entries` : "CHAIN BROKEN"}</Chip>}>
      <ErrorBanner error={error} />
      <div className="mb-3 flex gap-2">
        <input className={`${inputCls} max-w-xs`} placeholder="Filter by booklet ID" value={filter} onChange={(e) => setFilter(e.target.value)} />
        <Button tone="secondary" onClick={() => load(filter)}>Filter</Button>
      </div>
      <div className="max-h-[70vh] overflow-auto">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-white text-left text-slate-500"><tr><th>#</th><th>Time (UTC)</th><th>Actor</th><th>Action</th><th>Details</th></tr></thead>
          <tbody>
            {data?.entries.slice().reverse().map((e) => (
              <tr key={e.seq} className="border-t border-slate-100 align-top">
                <td className="py-1 font-mono">{e.seq}</td>
                <td className="whitespace-nowrap font-mono">{e.timestamp.slice(0, 19).replace("T", " ")}</td>
                <td>{e.actor}</td>
                <td className="font-medium">{e.action.replace(/_/g, " ")}</td>
                <td className="font-mono text-slate-600">{JSON.stringify(e.data)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
