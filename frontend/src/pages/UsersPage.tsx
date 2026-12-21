import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, type AdminUser, type Exam, type Role } from "../lib/api";
import { ROLE_LABEL } from "../lib/auth";
import { useDemoMode } from "../lib/mode";
import { Button, Card, Chip, ErrorBanner, Field, inputCls, Notice } from "../components/ui";

// Admin only: teacher and scanner accounts, and which examinations each may see.
export default function UsersPage() {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [exams, setExams] = useState<Exam[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [demo] = useDemoMode();
  const refresh = useCallback(() => {
    Promise.all([api.users(), api.exams(demo)]).then(([u, e]) => { setUsers(u); setExams(e); }).catch((e) => setError(e.message));
  }, [demo]);
  useEffect(refresh, [refresh]);
  const run = async (f: () => Promise<unknown>, ok: string) => {
    setError(null); setInfo(null);
    try { await f(); setInfo(ok); refresh(); } catch (e) { setError((e as Error).message); }
  };
  const staff = users.filter((u) => u.role !== "admin");

  const toggle = (exam: Exam, uid: number, on: boolean) => run(async () => {
    const cur = await api.assignments(exam.id);
    await api.setAssignments(exam.id, on ? [...new Set([...cur, uid])] : cur.filter((x) => x !== uid));
  }, "Assignment saved.");

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Users & assignments</h1>
      <ErrorBanner error={error} onClose={() => setError(null)} />
      {info && <Notice>{info}</Notice>}
      {users.some((u) => u.needs_review) && <Notice tone="warn">Some accounts were changed by the role update and need your check (marked “check”). Confirm their role, then clear the flag.</Notice>}
      <NewUser onDone={(m) => { setInfo(m); refresh(); }} onError={setError} />
      <Card title="Accounts">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase text-slate-500"><tr><th className="py-1">User</th><th>Role</th><th>Status</th><th>Assigned exams</th><th className="text-right">Actions</th></tr></thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id} className="border-t border-slate-100 align-top">
                  <td className="py-1.5"><b>{u.display_name}</b> <span className="font-mono text-xs text-slate-500">{u.username}</span>
                    {u.needs_review && <div className="text-xs text-amber-800">check: {u.review_note}</div>}</td>
                  <td>{u.role === "admin" ? ROLE_LABEL.admin : (
                    <select aria-label={`Role of ${u.username}`} className="rounded border border-slate-300 px-1 py-0.5 text-sm" value={u.role}
                      onChange={(e) => run(() => api.patchUser(u.id, { role: e.target.value as Role }), `Role of ${u.username} changed.`)}>
                      <option value="teacher">Teacher</option><option value="scanner">Scanner</option>
                    </select>)}</td>
                  <td><Chip className={u.active ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-600"}>{u.active ? "active" : "disabled"}</Chip></td>
                  <td className="text-xs">{u.role === "admin" ? "all" : (u.exam_ids.length ? `${u.exam_ids.length} exam(s)` : <span className="text-amber-700">none</span>)}</td>
                  <td className="space-x-1 text-right">
                    {u.needs_review && <Button tone="ghost" onClick={() => run(() => api.patchUser(u.id, { clear_review: true }), "Checked.")}>Mark checked</Button>}
                    {u.role !== "admin" && <Button tone="ghost" onClick={() => run(() => api.patchUser(u.id, { active: !u.active }), u.active ? "Account disabled." : "Account enabled.")}>{u.active ? "Disable" : "Enable"}</Button>}
                    <Button tone="ghost" onClick={() => { const pw = prompt(`New password for ${u.username} (at least 10 characters):`); if (pw) run(() => api.patchUser(u.id, { password: pw }), "Password reset."); }}>Reset password</Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title="Exam assignments (teachers and scanners see only the exams ticked here)">
        {exams.length === 0 ? <p className="text-sm text-slate-500">No exams{demo ? " in Demo mode" : ""}.</p> : (
          <div className="overflow-x-auto">
            <table className="text-sm">
              <thead><tr><th className="py-1 pr-4 text-left text-xs uppercase text-slate-500">Exam</th>{staff.map((u) => <th key={u.id} className="px-2 text-xs font-medium">{u.username}<div className="font-normal text-slate-500">{ROLE_LABEL[u.role]}</div></th>)}</tr></thead>
              <tbody>{exams.map((e) => (
                <tr key={e.id} className="border-t border-slate-100">
                  <td className="py-1.5 pr-4">{e.title} <span className="text-xs text-slate-500">{e.set_id}</span></td>
                  {staff.map((u) => <td key={u.id} className="text-center">
                    <input type="checkbox" aria-label={`Assign ${u.username} to ${e.set_id}`} checked={u.exam_ids.includes(e.id)} onChange={(ev) => toggle(e, u.id, ev.target.checked)} />
                  </td>)}
                </tr>))}
              </tbody>
            </table>
          </div>)}
      </Card>
    </div>
  );
}

function NewUser({ onDone, onError }: { onDone: (m: string) => void; onError: (s: string) => void }) {
  const [f, setF] = useState({ username: "", display_name: "", role: "teacher" as Role, password: "" });
  async function submit(e: FormEvent) {
    e.preventDefault();
    try { await api.addUser(f); onDone(`Account ${f.username} created. Assign it to an exam below.`); setF({ ...f, username: "", display_name: "", password: "" }); }
    catch (err) { onError((err as Error).message); }
  }
  return (
    <Card title="Add a teacher or scanner">
      <form onSubmit={submit} className="grid grid-cols-1 items-end gap-3 md:grid-cols-[1fr_1fr_auto_1fr_auto]">
        <Field label="Username"><input className={inputCls} value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} required minLength={3} pattern="[A-Za-z0-9._\-]+" /></Field>
        <Field label="Full name"><input className={inputCls} value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} required /></Field>
        <Field label="Role"><select className={inputCls} value={f.role} onChange={(e) => setF({ ...f, role: e.target.value as Role })}><option value="teacher">Teacher</option><option value="scanner">Scanner</option></select></Field>
        <Field label="Initial password (10+ characters)"><input className={inputCls} type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required minLength={10} /></Field>
        <Button type="submit">Add</Button>
      </form>
    </Card>
  );
}
