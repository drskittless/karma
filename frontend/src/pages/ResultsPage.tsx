import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Exam, type ExamStats, type ResultRow } from "../lib/api";
import { can, useAuth } from "../lib/auth";
import { marks } from "../lib/format";
import { useDemoMode } from "../lib/mode";
import { Button, Card, Chip, ErrorBanner, Notice } from "../components/ui";

const STATUS: Record<ResultRow["status"], string> = {
  capture: "bg-amber-100 text-amber-800", "in evaluation": "bg-indigo-100 text-indigo-800", finalised: "bg-sky-100 text-sky-800",
  returned: "bg-rose-100 text-rose-800", published: "bg-emerald-100 text-emerald-800",
};

export default function ResultsPage() {
  const { user } = useAuth();
  const [demo] = useDemoMode();
  const [exams, setExams] = useState<Exam[]>([]);
  const [eid, setEid] = useState<number | null>(null);
  const [rows, setRows] = useState<ResultRow[]>([]);
  const [stats, setStats] = useState<ExamStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.exams(demo).then((e) => { setExams(e); setEid((c) => c ?? e[0]?.id ?? null); }).catch((e) => setError(e.message)); }, [demo]);
  const load = useCallback(() => {
    if (eid === null) return;
    Promise.all([api.results(eid), api.stats(eid)]).then(([r, s]) => { setRows(r); setStats(s); }).catch((e) => setError(e.message));
  }, [eid]);
  useEffect(load, [load]);
  const run = async (f: () => Promise<unknown>) => { setError(null); try { await f(); load(); } catch (e) { setError((e as Error).message); } };
  const publisher = can(user, "publish_results");
  const finalised = rows.filter((r) => r.status === "finalised");

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <h1 className="text-xl font-semibold">Results & statistics</h1>
        <select aria-label="Exam" className="rounded border border-slate-300 px-2 py-1 text-sm" value={eid ?? ""} onChange={(e) => setEid(Number(e.target.value))}>
          {exams.map((e) => <option key={e.id} value={e.id}>{e.title} · {e.set_id}</option>)}
        </select>
        {can(user, "export_results") && eid !== null && <div className="ml-auto flex gap-2">
          <Button tone="secondary" onClick={() => run(() => api.downloadResults(eid, "csv"))}>Export CSV</Button>
          <Button tone="secondary" onClick={() => run(() => api.downloadResults(eid, "xlsx"))}>Export Excel</Button>
          <Button tone="secondary" onClick={() => window.print()}>Print / PDF</Button>
        </div>}
      </div>
      <ErrorBanner error={error} onClose={() => setError(null)} />
      {stats && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
          {[["Answer sheets", stats.booklets], ["Finalised", stats.finalised], ["Published", stats.by_status.published ?? 0],
            ["Open rescans", stats.open_rescans], ["Mean", stats.mean ?? "—"], ["Pass / fail", stats.passed !== undefined ? `${stats.passed} / ${stats.failed}` : "—"]]
            .map(([k, v]) => <div key={k} className="rounded-lg border border-slate-200 bg-white p-3"><div className="text-xs text-slate-500">{k}</div><div className="text-xl font-semibold">{v}</div></div>)}
        </div>
      )}
      {publisher && finalised.length > 0 && <Notice>{finalised.length} finalised answer sheet(s) waiting to be published. The total was recalculated by the server from the teacher’s decisions.</Notice>}
      <Card title="Answer sheets">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase text-slate-500"><tr><th className="py-1">Booklet</th><th>Roll no.</th><th>Status</th><th>Total</th><th>%</th><th>Result</th><th>Finalised by</th><th className="no-print text-right">Actions</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={8} className="py-2 text-slate-400">No answer sheets.</td></tr>}
              {rows.map((r) => (
                <tr key={r.booklet_pk} className="border-t border-slate-100">
                  <td className="py-1.5 font-mono">{r.booklet_id}</td><td>{r.roll_number || "—"}</td>
                  <td><Chip className={STATUS[r.status]}>{r.status}</Chip></td>
                  <td>{r.total !== null ? `${marks(r.total)} / ${marks(r.max_marks ?? "")}` : "—"}</td>
                  <td>{r.percentage ?? "—"}</td><td>{r.pass_fail ?? "—"}</td><td>{r.finalised_by ?? "—"}</td>
                  <td className="no-print space-x-1 text-right">
                    {(r.status === "finalised" || r.status === "published") && <Link to={`/booklets/${r.booklet_pk}/report`}><Button tone="ghost">Marksheet</Button></Link>}
                    {publisher && r.status === "finalised" && <>
                      <Button tone="success" onClick={() => { if (confirm(`Publish the result of ${r.booklet_id} (${marks(r.total ?? "")})?`)) run(() => api.publish(r.booklet_pk)); }}>Publish</Button>
                      <Button tone="secondary" onClick={() => { const why = prompt("Why is it going back to the teacher?"); if (why && why.trim().length >= 3) run(() => api.returnToTeacher(r.booklet_pk, why)); }}>Return to teacher</Button>
                    </>}
                  </td>
                </tr>))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
