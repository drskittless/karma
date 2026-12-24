import { useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { api } from "../lib/api";
import { can, ROLE_LABEL, useAuth } from "../lib/auth";
import { useDemoMode } from "../lib/mode";

// One sidebar per role. Items appear only when the role has the permission; the server checks again.
const NAV: { to: string; label: string; perm?: string; end?: boolean }[] = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/rescans", label: "Rescan requests", perm: "capture" },
  { to: "/try", label: "Try one question", perm: "review_answers" },
  { to: "/sheet-tester", label: "Answer Sheet Tester (trial)", perm: "review_answers" },
  { to: "/results", label: "Results & statistics", perm: "view_stats" },
  { to: "/users", label: "Users & assignments", perm: "manage_users" },
  { to: "/audit", label: "Audit log", perm: "view_audit" },
  { to: "/settings", label: "Settings", perm: "manage_settings" },
];

export default function Layout() {
  const { user, logout } = useAuth();
  const [demo, setDemo] = useDemoMode();
  const [open, setOpen] = useState(false);
  const [tester, setTester] = useState(false);              // the server setting; off hides the trial page
  const mayTest = can(user, "review_answers");
  useEffect(() => {
    if (mayTest) api.health().then((h) => setTester(!!h?.capabilities?.sheet_tester)).catch(() => undefined);
  }, [mayTest]);
  const nav = ({ isActive }: { isActive: boolean }) =>
    `block rounded px-3 py-2 text-sm ${isActive ? "bg-indigo-800 font-semibold text-white" : "text-indigo-100 hover:bg-indigo-800/60"}`;
  const items = NAV.filter((n) => n.to !== "/sheet-tester" || tester).filter((n) => !n.perm || can(user, n.perm) || (n.to === "/rescans" && can(user, "request_rescan") && user?.role !== "admin"));
  return (
    <div className="min-h-screen md:flex">
      <aside className={`no-print bg-indigo-900 text-white md:sticky md:top-0 md:flex md:h-screen md:w-56 md:shrink-0 md:flex-col ${open ? "" : "max-md:hidden"}`}>
        <Link to="/" className="block px-4 py-3">
          <span className="text-lg font-bold tracking-wide">Rubrica</span>
          <span className="block text-[11px] leading-tight text-indigo-200">Intelligent Examination Evaluation System</span>
        </Link>
        <div className="px-4 pb-2 text-xs text-indigo-200">{user?.display_name} · <span className="font-semibold uppercase tracking-wide text-indigo-100">{ROLE_LABEL[user?.role ?? ""] ?? user?.role}</span></div>
        <nav className="flex-1 space-y-0.5 px-2" aria-label="Main">
          {items.map((n) => <NavLink key={n.to} to={n.to} end={n.end} className={nav} onClick={() => setOpen(false)}>{n.label}</NavLink>)}
        </nav>
        <div className="space-y-2 border-t border-indigo-800 px-4 py-3 text-xs">
          <label className="flex cursor-pointer items-center gap-1.5 text-indigo-100" title="Demo Mode lists only synthetic demonstration exams">
            <input type="checkbox" checked={demo} onChange={(e) => setDemo(e.target.checked)} /> Demo mode
          </label>
          <button onClick={logout} className="w-full rounded border border-indigo-400 px-2 py-1 text-indigo-100 hover:bg-indigo-800">Sign out</button>
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <div className="no-print flex items-center gap-2 bg-indigo-900 px-3 py-2 text-white md:hidden">
          <button onClick={() => setOpen(!open)} aria-label="Menu" className="rounded border border-indigo-400 px-2">☰</button>
          <span className="font-bold">Rubrica</span>
        </div>
        {demo
          ? <div className="no-print bg-fuchsia-600 px-4 py-0.5 text-center text-xs font-semibold text-white">
              DEMO MODE · synthetic demonstration exams only · not real candidates · switch off to see uploaded documents
            </div>
          : <div className="no-print bg-amber-400 px-4 py-0.5 text-center text-xs font-medium text-amber-950">
              Pilot · authorised material only · the teacher's marks are final · AI suggestions only where the administrator enabled them
            </div>}
        <main className="mx-auto max-w-[1600px] p-4"><Outlet /></main>
      </div>
    </div>
  );
}
