import { useState, type FormEvent } from "react";
import { useAuth } from "../lib/auth";
import { Button, ErrorBanner, Field, inputCls } from "../components/ui";

// Home screen: one tab per role. The tab only pre-fills the username; the server decides the role from the account.
const TABS = [
  { role: "admin", label: "Admin", blurb: "Create exams, upload the question paper and Official Answer Key, activate the scheme, publish results." },
  { role: "teacher", label: "Teacher", blurb: "Review the answer snippets the machine was unsure about, approve each student's score, finalise." },
  { role: "scanner", label: "Scanner", blurb: "Upload the scanned PDFs of all students, check page quality, complete rescan requests." },
] as const;

export default function Login() {
  const { login } = useAuth();
  const [tab, setTab] = useState<(typeof TABS)[number]["role"]>("teacher");
  const [username, setU] = useState("teacher");
  const [password, setP] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cur = TABS.find((t) => t.role === tab)!;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try { await login(username, password); }
    catch (err) { setError((err as Error).message); }
    finally { setBusy(false); }
  }

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-gradient-to-br from-indigo-900 to-slate-800 p-4">
      <h1 className="text-4xl font-bold tracking-wide text-white">Rubrica</h1>
      <p className="mb-6 text-sm text-indigo-200">Intelligent Examination Evaluation System</p>
      <div className="w-full max-w-md rounded-xl bg-white shadow-xl">
        <div className="grid grid-cols-3 border-b border-slate-200" role="tablist" aria-label="Sign in as">
          {TABS.map((t) => (
            <button key={t.role} type="button" role="tab" aria-selected={tab === t.role}
              onClick={() => { setTab(t.role); setU(t.role); setP(""); setError(null); }}
              className={`py-3 text-sm font-semibold ${tab === t.role ? "border-b-2 border-indigo-700 text-indigo-800" : "text-slate-500 hover:text-slate-800"}`}>{t.label}</button>
          ))}
        </div>
        <form onSubmit={submit} className="p-6">
          <p className="mb-4 text-sm text-slate-600">{cur.blurb}</p>
          <ErrorBanner error={error} />
          <div className="space-y-3">
            <Field label="Username"><input className={inputCls} value={username} onChange={(e) => setU(e.target.value)} autoComplete="username" required /></Field>
            <Field label="Password"><input className={inputCls} type="password" value={password} onChange={(e) => setP(e.target.value)} autoComplete="current-password" required autoFocus /></Field>
          </div>
          <Button type="submit" disabled={busy} className="mt-5 w-full">{busy ? "Signing in…" : `Sign in as ${cur.label}`}</Button>
          <p className="mt-4 text-xs text-slate-400">Local pilot on this computer only. Authorised material only.</p>
        </form>
      </div>
    </div>
  );
}
