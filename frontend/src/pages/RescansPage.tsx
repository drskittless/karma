import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type RescanRequest } from "../lib/api";
import { can, useAuth } from "../lib/auth";
import { Button, Card, ErrorBanner } from "../components/ui";

// Scanner: open requests to complete. Teacher: requests they raised and their outcome.
export default function RescansPage() {
  const { user } = useAuth();
  const [tab, setTab] = useState<"open" | "done">("open");
  const [rows, setRows] = useState<RescanRequest[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.rescanRequests(tab).then(setRows).catch((e) => setError(e.message)); }, [tab]);
  return (
    <Card title="Rescan requests" actions={<div className="flex gap-1" role="tablist">
      {(["open", "done"] as const).map((k) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
        className={`rounded px-2 py-1 text-sm ${tab === k ? "bg-indigo-700 text-white" : "hover:bg-slate-100"}`}>{k === "open" ? "Open" : "Completed"}</button>)}
    </div>}>
      <ErrorBanner error={error} />
      <table className="w-full text-sm">
        <thead className="text-left text-xs uppercase text-slate-500"><tr><th className="py-1">Booklet</th><th>Page</th><th>Reason</th><th>Requested by</th><th>{tab === "done" ? "Completed by" : ""}</th><th /></tr></thead>
        <tbody>
          {rows.length === 0 && <tr><td colSpan={6} className="py-2 text-slate-400">{tab === "open" ? "No open requests." : "None completed yet."}</td></tr>}
          {rows.map((r) => (
            <tr key={r.id} className="border-t border-slate-100">
              <td className="py-1.5 font-mono">{r.booklet_id}</td><td>{r.page_no}</td><td>{r.reason}</td><td>{r.requested_by}</td>
              <td>{r.completed_by ? `${r.completed_by} (revision ${r.new_revision})` : ""}</td>
              <td className="text-right"><Link to={`/booklets/${r.booklet_pk}/capture`}><Button tone="ghost">{tab === "open" && can(user, "rescan") ? "Rescan page" : "Open scans"}</Button></Link></td>
            </tr>))}
        </tbody>
      </table>
    </Card>
  );
}
