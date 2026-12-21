import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Card, ErrorBanner } from "../components/ui";

// Admin only. Read-only view of the server configuration (changed in the server's environment, not here).
export default function SettingsPage() {
  const [s, setS] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.settings().then(setS).catch((e) => setError(e.message)); }, []);
  return (
    <Card title="Settings (read-only)">
      <ErrorBanner error={error} />
      <p className="mb-3 text-sm text-slate-600">These are set when the server starts (environment variables KARMA_*). AI suggestions are switched on or off per exam on each exam’s page.</p>
      {s && <dl className="grid grid-cols-1 gap-x-6 gap-y-1 text-sm md:grid-cols-[max-content_1fr]">
        {Object.entries(s).map(([k, v]) => <div key={k} className="contents"><dt className="font-medium text-slate-700">{k.replace(/_/g, " ")}</dt><dd className="font-mono text-slate-800">{String(v)}</dd></div>)}
      </dl>}
    </Card>
  );
}
