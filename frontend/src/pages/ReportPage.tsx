import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Report } from "../lib/api";
import Marksheet from "../components/Marksheet";
import { Button, ErrorBanner } from "../components/ui";

export default function ReportPage() {
  const id = Number(useParams().id);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.report(id).then(setReport).catch((e) => setError(e.message)); }, [id]);
  return (
    <div className="space-y-3">
      <div className="no-print flex items-center gap-3">
        <Link to="/" className="text-sm text-indigo-700">← Dashboard</Link>
        <Link to={`/booklets/${id}/mark`} className="text-sm text-indigo-700">Evaluation</Link>
        {report && <span className="ml-auto flex gap-2">
          <Button tone="secondary" onClick={() => api.downloadReport(id, "csv").catch((e) => setError(e.message))}>Download CSV</Button>
          <Button tone="secondary" onClick={() => api.downloadReport(id, "json").catch((e) => setError(e.message))}>Download JSON</Button>
          <Button onClick={() => window.print()}>Print / save as PDF</Button>
        </span>}
      </div>
      <ErrorBanner error={error} />
      {report && <Marksheet report={report} />}
    </div>
  );
}
