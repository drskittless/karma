import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, session, type User } from "./api";

interface AuthCtx { user: User | null; ready: boolean; login: (u: string, p: string) => Promise<void>; logout: () => Promise<void> }
const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!session.token) { setReady(true); return; }
    api.me().then(setUser).catch(() => session.set(null)).finally(() => setReady(true));
  }, []);

  const login = useCallback(async (u: string, p: string) => {
    const r = await api.login(u, p);
    session.set(r.token);
    setUser(r.user);
  }, []);

  const logout = useCallback(async () => {
    try { await api.logout(); } catch { /* already signed out */ }
    session.set(null);
    setUser(null);
  }, []);

  return <Ctx.Provider value={{ user, ready, login, logout }}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthCtx {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth outside AuthProvider");
  return c;
}

// Mirrors karma.access.PERMISSIONS (D27) so controls are hidden for actions the server would refuse anyway.
// The server is the authority: every endpoint checks the same permission again.
const PERMS: Record<string, string[]> = {
  admin: ["configure", "manage_users", "upload_reference", "activate_scheme", "request_rescan", "view_answer_key",
    "review_answers", "view_stats", "publish_results", "export_results", "view_audit", "manage_settings"],
  teacher: ["capture", "confirm_blank", "release", "request_rescan", "view_answer_key", "initiate_ai", "review_answers",
    "mark", "relink", "refer", "adjudicate", "sign_off", "view_stats"],
  scanner: ["capture", "confirm_blank", "release", "rescan"],
};
export const can = (u: User | null, action: string) => !!u && PERMS[u.role]?.includes(action);
export const ROLE_LABEL: Record<string, string> = { admin: "Administrator", teacher: "Teacher", scanner: "Scanner" };
