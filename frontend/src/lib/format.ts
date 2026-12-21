import type { Decision, QState, Step } from "./api";

// Marks arrive as exact fraction strings from the server ("3/2"); display them CBSE-style ("1½").
export function marks(s: string | number | null | undefined): string {
  if (s === null || s === undefined) return "—";
  const str = String(s);
  const m = str.match(/^(-?\d+)\/(\d+)$/);
  if (!m) return str;
  const n = Number(m[1]), d = Number(m[2]);
  const whole = Math.trunc(n / d), rest = Math.abs(n % d);
  if (d === 2 && rest === 1) return `${whole === 0 ? (n < 0 ? "-" : "") : whole}½`;
  return `${(n / d).toFixed(2).replace(/\.?0+$/, "")}`;
}

export function stepMarks(step: Step, tick: string): string {
  const [n, d] = tick.includes("/") ? tick.split("/").map(Number) : [Number(tick), 1];
  return marks(`${step.ticks * n}/${d}`);
}

// Zero and "no decision" are different states and must never look alike.
export const STATE_LABEL: Record<QState, string> = {
  marked: "Marked",
  confirmed_blank: "Blank (confirmed)",
  excluded_by_choice: "Not marked (choice rule)",
  pending: "Awaiting decision",
  referred: "Flagged — resolve before finalising",
};

export const STATE_STYLE: Record<QState, string> = {
  marked: "bg-emerald-100 text-emerald-800",
  confirmed_blank: "bg-slate-200 text-slate-700",
  excluded_by_choice: "bg-slate-100 text-slate-500",
  pending: "bg-amber-100 text-amber-800",
  referred: "bg-rose-100 text-rose-800",
};

export function questionMarkText(state: QState, m: string, max: string): string {
  if (state === "marked") return `${marks(m)} / ${marks(max)}`;
  if (state === "confirmed_blank") return `Blank — 0 / ${marks(max)}`;
  return `— / ${marks(max)}`;
}

export const DECISION_LABEL: Record<Decision, string> = { award: "Awarded", no_award: "Not awarded", hold: "Held" };

export function pct(n: number | null | undefined): string {
  return n === null || n === undefined ? "—" : `${n.toFixed(2).replace(/\.00$/, "")}%`;
}
