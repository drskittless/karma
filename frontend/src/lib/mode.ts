import { useSyncExternalStore } from "react";

// Demo Mode shows only exams flagged as synthetic demos; the normal (operational) mode shows only real uploads.
// Kept per browser tab, off by default, and always visible in the header banner.
const KEY = "karma.demo";
const listeners = new Set<() => void>();

export const demoMode = {
  get: () => sessionStorage.getItem(KEY) === "1",
  set(on: boolean) {
    if (on) sessionStorage.setItem(KEY, "1"); else sessionStorage.removeItem(KEY);
    listeners.forEach((f) => f());
  },
};

export function useDemoMode(): [boolean, (on: boolean) => void] {
  const on = useSyncExternalStore((f) => { listeners.add(f); return () => listeners.delete(f); }, demoMode.get);
  return [on, demoMode.set];
}
