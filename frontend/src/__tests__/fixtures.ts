import type { Report, Workspace } from "../lib/api";

export const scheme = {
  set_id: "X", version: "v1", tick: "1/2", source: "synthetic",
  questions: [
    { id: "Q21", section: "B", title: "AP", choice_rule: "refer", options: [
      { id: "A", steps: [
        { id: "A1", ticks: 1, description: "t60 = 126", prerequisites: [], carry_forward: false, check_result: "126", check_method: "" },
        { id: "A2", ticks: 1, description: "t51 = 108", prerequisites: [], carry_forward: false, check_result: "108", check_method: "" },
      ] },
      { id: "B", steps: [{ id: "B1", ticks: 2, description: "n = 33", prerequisites: [], carry_forward: false, check_result: "", check_method: "" }] },
    ] },
    { id: "Q22", section: "B", title: "Equations", choice_rule: "single", options: [
      { id: "A", steps: [{ id: "S1", ticks: 2, description: "A+B=90", prerequisites: [], carry_forward: false, check_result: "", check_method: "" }] },
    ] },
  ],
};

export function workspace(over: Partial<Workspace> = {}): Workspace {
  return {
    booklet: { id: 7, booklet_id: "BK0001", exam_id: 1, set_id: "X", expected_pages: 2, pages: [], confirmed_blanks: [], discrepancies: [], released: true, marking_started: true, scheme: null },
    scheme, scheme_id: 1, scheme_fingerprint: "f".repeat(64),
    revisions: { Q21: 3, Q22: 0 }, marks: [], invalidated: [], attempted: {}, referred: {}, adjudicated: {}, blank_confirmed: [],
    regions: [],
    automation: { questions: {}, service_ms: null, timed_runs: 0, marking: [] },
    result: {
      booklet_id: "BK0001", scheme_version: "v1", scheme_fingerprint: "f".repeat(64), tick: "1/2", total_ticks: 0, total: "0", max_total: "2",
      unresolved: ["Q21", "Q22"],
      questions: {
        Q21: { question_id: "Q21", state: "pending", ticks: 0, marks: "0", option_id: null, excluded_options: [], notes: [], max_marks: "1", section: "B", title: "AP" },
        Q22: { question_id: "Q22", state: "pending", ticks: 0, marks: "0", option_id: null, excluded_options: [], notes: [], max_marks: "1", section: "B", title: "Equations" },
      },
    },
    machine_marks: "AI suggestions are not enabled for this examination",
    ...over,
  };
}

export const report: Report = {
  booklet_id: "BK0001", set_id: "X", exam_title: "Synthetic maths", scheme_version: "v1", scheme_fingerprint: "a".repeat(64),
  signed_by: "teacher", signed_at: "2026-12-19T10:00:00+00:00", receipt_token: "r".repeat(64), total: "3/2", max_total: "2", percentage: 75,
  sections: [{ section: "B", marks: "3/2", max_marks: "2", percentage: 75 }],
  questions: [
    { question_id: "Q21", state: "marked", ticks: 2, marks: "1", option_id: "A", excluded_options: [], notes: [], max_marks: "1", section: "B", title: "AP",
      steps: [{ step_id: "A1", description: "t60 = 126", marks: "1/2", decision: "award" }, { step_id: "A2", description: "t51 = 108", marks: "1/2", decision: "award" }] },
    { question_id: "Q22", state: "confirmed_blank", ticks: 0, marks: "0", option_id: null, excluded_options: [], notes: [], max_marks: "1", section: "B", title: "Equations", steps: [] },
  ],
  note: "Marks are the teacher's decisions under the signed scheme, recomputed by the server.",
};
