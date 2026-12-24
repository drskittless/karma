// Typed client for the KARMA API (karma_web/routers/). The token is kept in sessionStorage (cleared with the tab).

export type Role = "admin" | "teacher" | "scanner";
export interface User { username: string; display_name: string; role: Role }

export interface Step {
  id: string; ticks: number; description: string; prerequisites: string[]; carry_forward: boolean;
  check_result: string; check_method: string;
}
export interface Option { id: string; steps: Step[] }
export interface Question { id: string; section: string; title: string; choice_rule: string; options: Option[]; marks?: string; marks_from?: string; group?: string; pick?: number }
export interface SchemeDoc { set_id: string; version: string; tick: string; source: string; questions: Question[] }
export interface SchemeRow {
  id: number; version: string; status: "draft" | "reviewed" | "signed"; author: string; reviewer: string | null;
  signer: string | null; fingerprint: string | null; doc?: SchemeDoc; incomplete?: string[]; max_marks?: string;
 auto_activation?: string;}
export interface Exam {
  id: number; set_id: string; title: string; expected_pages: number; question_paper_sha: string | null;
  scheme_pdf_sha: string | null; scheme_text_chars: number; schemes?: SchemeRow[]; booklets?: number;
  documents?: RefDocs | Record<string, never>; demo?: boolean; closed?: boolean; closed_by?: string | null; closed_reason?: string | null; closed_at?: string | null;
  class_name?: string; subject?: string; session_name?: string; exam_date?: string; duration_minutes?: number | null;
  auto_mark?: boolean;
  max_marks?: string; pass_marks?: string; ai_suggestions?: boolean; review_threshold?: number; reader?: Reader; reader_kind?: "text" | "maths"; assigned?: { teacher: number; scanner: number }; ai_authorisation_ref?: string; ai_enabled_by?: string | null;
}
export type Reader = "" | "text" | "maths";            // "" = automatic from the subject
export type ExamMeta = Partial<Pick<Exam, "title" | "expected_pages" | "class_name" | "subject" | "session_name" | "exam_date" | "duration_minutes" | "max_marks" | "pass_marks" | "auto_mark">>;
export interface MachineItem {
  id: number; question_id: string; option_id: string; step_id: string; description: string; max_marks: string;
  suggestion: "award" | "no_award" | "none"; marks: string; confidence: number; needs_teacher: boolean; reason: string;
  page_no: number | null; revision: number | null; box: [number, number, number, number] | null; line: string;
  view_sha: string | null; status: "open" | "accepted" | "changed"; decided_by: string | null;
}
export interface PageImageRef { page_no: number; revision: number; view_sha: string }
export interface MachineReview {
  booklet_id: string; roll_number: string; threshold: number; released: boolean; marking_started: boolean; stale: boolean; reading: boolean;
  model_version: string; machine_draft_total: string; max_total: string | null;
  counts: { needs_teacher: number; confident_open: number; decided: number }; items: MachineItem[]; note: string;
}
export interface AdminUser { id: number; username: string; display_name: string; role: Role; active: boolean; needs_review: boolean; review_note: string; exam_ids: number[] }
export interface RescanRequest {
  id: number; booklet_pk: number; booklet_id: string; exam_id: number; page_no: number; reason: string; requested_by: string;
  status: "open" | "done" | "cancelled"; completed_by: string | null; new_revision: number | null; created_at: string | null; completed_at: string | null;
}
export interface ResultRow {
  booklet_pk: number; booklet_id: string; roll_number: string; status: "capture" | "in evaluation" | "finalised" | "returned" | "published";
  total: string | null; max_marks: string | null; percentage: number | null; pass_fail: "pass" | "fail" | null;
  finalised_by: string | null; published_by: string | null; published_at: string | null;
}
export interface ExamStats {
  booklets: number; by_status: Record<string, number>; open_rescans: number; finalised: number;
  mean?: number; median?: number; min?: number; max?: number; passed?: number; failed?: number;
}
export type DocKind = "answer_booklet" | "question_paper" | "answer_key";
export interface Doc {
  doc_id: string; kind: DocKind; exam_id: number; booklet_pk: number | null; sha256: string; filename: string; size: number;
  pages: number; status: "queued" | "processing" | "processed" | "failed"; pages_done: number; message: string;
  superseded: boolean; uploaded_by: string; created_at: string | null; processed_at: string | null;
}
export interface ReadLine { text: string; confidence: number; box: [number, number, number, number] }
export interface DocPage {
  page_no: number; revision: number; image_sha: string; view_sha: string; rotation: number; rotation_basis: string;
  text_source: string; text: string; lines: ReadLine[]; markers: { number: number; y: number; text: string }[]; seconds: number;
  quality?: { sharpness?: number; edge_ink?: number; flags?: string[] };
}
export type RefDocs = { question_paper: Doc | null; answer_key: Doc | null };
export interface Suggestion {
  id: number; page_no: number; revision: number; question_id: string; box: [number, number, number, number];
  evidence: string; status: "open" | "accepted" | "dismissed"; decided_by: string | null; region_id: number | null;
}
export interface Page {
  page_no: number; revision: number; sha256: string; blank_suspected: boolean; reason: string; current: boolean;
  booklet_id: string; view_sha?: string; rotation?: number; rotation_basis?: string; text_source?: string | null;
  processed?: boolean; quality_flags?: string[];
}
export interface Discrepancy { kind: string; page_no: number | null; detail: string }
export interface BookletState {
  id: number; booklet_id: string; exam_id: number; set_id: string; expected_pages: number; pages: Page[];
  confirmed_blanks: number[]; discrepancies: Discrepancy[]; released: boolean; marking_started: boolean;
  scheme: SchemeRow | null; document?: Doc | null; demo?: boolean;
  roll_number?: string; submitted_by?: string; rescan_requests?: RescanRequest[];
}
export interface BookletSummary {
  id: number; booklet_id: string; exam_id: number; pages: number; discrepancies: number; released: boolean;
  marking_started: boolean; unresolved: number | null; exported: boolean; stale_export: boolean; document?: Doc | null;
  roll_number?: string; submitted_by?: string; open_rescans?: number; returned?: boolean; returned_reason?: string | null;
  published?: boolean; total?: string | null; referred?: number;
}
export type QState = "marked" | "confirmed_blank" | "excluded_by_choice" | "pending" | "referred";
export interface QuestionResult {
  question_id: string; state: QState; ticks: number; marks: string; option_id: string | null;
  excluded_options: string[]; notes: string[]; max_marks: string; section: string; title: string;
}
export interface Result {
  booklet_id: string; scheme_version: string; scheme_fingerprint: string; tick: string; total_ticks: number;
  total: string; max_total: string; unresolved: string[]; questions: Record<string, QuestionResult>;
}
export interface Region {
  id: number; page_no: number; revision: number; box: [number, number, number, number]; question_id: string;
  option_id: string; removed: boolean; stale: boolean; transcription: string | null;
  machine_reading: { text: string; confidence: number | null; model: string; latex?: string } | null;
}
export interface Mark {
  question_id: string; option_id: string; step_id: string; decision: Decision; examiner: string; reason: string;
}
export type Decision = "award" | "no_award" | "hold";
export interface Workspace {
  booklet: BookletState; scheme: SchemeDoc; scheme_id: number; scheme_fingerprint: string;
  revisions: Record<string, number>; marks: Mark[]; invalidated: { question_id: string; step_id: string }[];
  attempted: Record<string, string[]>; referred: Record<string, string>; adjudicated: Record<string, string>; not_counted?: Record<string, string>;
  blank_confirmed: string[]; regions: Region[]; result: Result; machine_marks: string; reference_documents?: RefDocs;
  automation: {
    questions: Record<string, { reason: string; steps: { step_id: string; evidence: string; awarded: string }[] }>;
    service_ms: number | null; timed_runs: number; marking: string[];
  };
  remarks?: Record<string, { text: string; author: string; at: string | null }>; rescan_requests?: RescanRequest[];
}
export interface Report {
  booklet_id: string; set_id: string; exam_title: string; scheme_version: string; scheme_fingerprint: string;
  signed_by: string; signed_at: string; receipt_token: string; total: string; max_total: string;
  percentage: number | null; sections: { section: string; marks: string; max_marks: string; percentage: number | null }[];
  questions: (QuestionResult & {
    steps: { step_id: string; description: string; marks: string; decision: Decision | null; awarded?: string;
      examiner?: string | null; evidence_pages?: number[]; justification?: string }[];
    transcription?: string; remark?: string; answer_regions?: { region_id: number; page_no: number; revision: number }[];
  })[];
  documents?: Record<DocKind, { doc_id: string; sha256: string; filename: string; pages: number } | null>;
  demo?: boolean; roll_number?: string; published_by?: string | null; published_at?: string | null;
  pass_marks?: string | null; passed?: boolean | null;
  note: string;
}
export interface Proposal {
  question_id: string; item_id: string; proposal: "evidenced" | "not_evidenced" | "refer" | string; proposed_ticks: number;
  model_version: string; detail: { option_id?: string; line?: string; reason?: string } | null; timestamp: string;
}
export interface TryQuestion {
  question_id: string; subject: "maths" | "theory" | "english"; question_text: string; max_marks: string; answer_image: string;
  steps: { id: string; description: string; marks: string; kind: string; accepted: string[] }[];
}
export interface TryResult {
  question_id: string; marks: string | null; suggested_marks: string | null; max_marks: string; confidence: number; route: "auto" | "teacher";
  steps: { step: string; awarded: string; suggested: string | null; evidence_text: string; confidence: number; box: [number, number, number, number] | null }[];
  reason: string; model: string; model_version: string; threshold: number; timings: Record<string, number>;
  lines_read: { text: string; confidence: number }[]; provisional: boolean;
}
export interface TesterSuggestion { marks: string | null; reason: string; confidence: number | null; read: { text: string; confidence: number }[];
  partial?: boolean; points?: { text: string; marks: string; state: "found" | "missing" | "teacher"; boxes: { page_no: number; box: [number, number, number, number] }[] }[];
  final?: string; final_expected?: string; final_ok?: boolean | null; final_boxes?: { page_no: number; box: [number, number, number, number] }[] }
export interface TesterBox {
  id: string; kind: "answer" | "evidence" | "line" | "heading" | "number"; box: [number, number, number, number]; confidence: number; answer: string | null;
  text?: string; reading?: string; reading_confidence?: number | null; question?: string | null; question_from?: "read" | "order" | "you" | null; label?: string; note?: string; suggestion?: TesterSuggestion | null;
}
export interface TesterQuestion { id: string; marks: string; text: string; expected: string; finals?: string[]; edited: boolean; page?: number; rule?: string; options: { description: string; marks: string; expected: string }[][] }
export interface TesterReport { subject: "maths" | "english"; questions: number; parts: number; pages: number; pages_total: number; marks: string; printed_marks: number | null; problems: string[]; blocked: boolean }
export interface TesterPage { page_no: number; revision: number; checked: boolean; boxes: TesterBox[] }
export interface TesterState {
  models: { name: string; problem: string }[]; busy: boolean;
  paper: "scan" | "read" | null; scheme: "scan" | "read" | null; questions: TesterQuestion[]; scheme_report?: TesterReport | null;
  sheet: { id: string; status: "ready" | "running" | "stopping" | "done" | "cancelled" | "failed"; message: string; done: number; total: number; problems: string[]; pages: TesterPage[] } | null;
}
export interface AuditEntry { seq: number; timestamp: string; actor: string; action: string; data: Record<string, unknown>; hash: string }

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(ApiError.text(detail));
  }
  static text(detail: unknown): string {
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object") {
      const d = detail as { message?: string; reasons?: string[]; discrepancies?: Discrepancy[]; problems?: string[] };
      const extra = d.reasons ?? d.problems ?? d.discrepancies?.map((x) => `${x.kind} (page ${x.page_no}): ${x.detail}`);
      if (d.message) return extra?.length ? `${d.message}: ${extra.join("; ")}` : d.message;
      if (Array.isArray(detail)) return detail.map((x: { msg?: string; loc?: (string | number)[] }) => {
        const field = String(x.loc?.at(-1) ?? "").replace(/_/g, " ");
        const msg = (x.msg ?? JSON.stringify(x)).replace(/^Value error, /, "");
        return field && field !== "body" ? `${field}: ${msg}` : msg;
      }).join("; ");
    }
    return "request failed";
  }
}

const KEY = "karma.token";
export const session = {
  get token() { return sessionStorage.getItem(KEY); },
  set(token: string | null) { if (token) sessionStorage.setItem(KEY, token); else sessionStorage.removeItem(KEY); },
};

async function call<T>(method: string, path: string, body?: unknown, form?: FormData): Promise<T> {
  const headers: Record<string, string> = {};
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api${path}`, { method, headers, body: form ?? (body !== undefined ? JSON.stringify(body) : undefined) });
  if (!res.ok) {
    let detail: unknown = res.statusText;
    try { detail = (await res.json()).detail; } catch { /* not JSON */ }
    if (res.status === 401) session.set(null);
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export const opId = () => crypto.randomUUID().replace(/-/g, "");

export const api = {
  login: (username: string, password: string) => call<{ token: string; user: User }>("POST", "/auth/login", { username, password }),
  logout: () => call("POST", "/auth/logout"),
  me: () => call<User>("GET", "/me"),
  health: () => call<{ ok: boolean; machine_reading: string; readers?: Record<string, { model: string | null; state: string; reason?: string }>; capabilities?: Record<string, string> }>("GET", "/health"),

  exams: (demo = false) => call<Exam[]>("GET", `/exams?demo=${demo}`),
  exam: (id: number) => call<Exam>("GET", `/exams/${id}`),
  closeExam: (id: number, reason: string) => call<Exam>("POST", `/exams/${id}/close`, { reason }),
  reopenExam: (id: number, reason: string) => call<Exam>("POST", `/exams/${id}/reopen`, { reason }),
  createExam: (b: { set_id: string; title: string; expected_pages: number; demo?: boolean; assign_all?: boolean } & ExamMeta) => call<Exam>("POST", "/exams", b),
  deleteExam: (id: number, confirm_set_id: string, keep_backup = true) =>
    call<{ deleted: string; answer_sheets: number; documents: number; files_removed: number; backup: string | null }>("POST", `/exams/${id}/delete`, { confirm_set_id, keep_backup }),
  editExam: (id: number, b: ExamMeta) => call<Exam>("PUT", `/exams/${id}`, b),
  setAi: (id: number, enabled: boolean, authorisation_ref = "") => call<Exam>("POST", `/exams/${id}/ai`, { enabled, authorisation_ref, confirm: enabled }),
  assignments: (id: number) => call<number[]>("GET", `/exams/${id}/assignments`),
  setAssignments: (id: number, user_ids: number[]) => call<number[]>("PUT", `/exams/${id}/assignments`, { user_ids }),
  results: (id: number) => call<ResultRow[]>("GET", `/exams/${id}/results`),
  stats: (id: number) => call<ExamStats>("GET", `/exams/${id}/stats`),
  downloadResults: (id: number, format: "csv" | "xlsx") => download(`/exams/${id}/results?format=${format}`, `results.${format}`),
  settings: () => call<Record<string, unknown>>("GET", "/settings"),
  users: () => call<AdminUser[]>("GET", "/users"),
  addUser: (b: { username: string; display_name: string; role: Role; password: string }) => call<AdminUser>("POST", "/users", b),
  patchUser: (id: number, b: { display_name?: string; role?: Role; active?: boolean; password?: string; clear_review?: boolean }) => call<AdminUser>("PATCH", `/users/${id}`, b),
  uploadQuestionPaper: (id: number, f: File) => call<Exam & { document: Doc }>("POST", `/exams/${id}/question-paper`, undefined, fd({ file: f })),
  uploadSchemePdf: (id: number, f: File) => call<Exam & { note: string; document: Doc; draft_scheme: SchemeRow | null; auto_activation: string }>("POST", `/exams/${id}/scheme-pdf`, undefined, fd({ file: f })),
  schemeText: (id: number) => call<{ text: string }>("GET", `/exams/${id}/scheme-text`),
  saveScheme: (sid: number, doc: SchemeDoc, split_equally = false) => call<SchemeRow>("PUT", `/schemes/${sid}`, { doc, split_equally }),
  activateScheme: (sid: number) => call<SchemeRow>("POST", `/schemes/${sid}/activate`),

  booklets: (demo = false) => call<BookletSummary[]>("GET", `/booklets?demo=${demo}`),
  examDocuments: (examId: number) => call<Doc[]>("GET", `/exams/${examId}/documents`),
  document: (docId: string) => call<Doc & { page_details: DocPage[] }>("GET", `/documents/${docId}`),
  processDocument: (docId: string) => call<Doc>("POST", `/documents/${docId}/process`),
  suggestions: (id: number) => call<Suggestion[]>("GET", `/booklets/${id}/suggestions`),
  acceptSuggestion: (sid: number, option_id: string, rev: number) => call<Workspace>("POST", `/suggestions/${sid}/accept`, { op_id: opId(), option_id, expected_revision: rev }),
  dismissSuggestion: (sid: number) => call<Suggestion>("POST", `/suggestions/${sid}/dismiss`),
  downloadReport: (id: number, format: "csv" | "json") => download(`/booklets/${id}/report/download?format=${format}`, `result.${format}`),
  uploadBooklet: (examId: number, bookletId: string, f: File, rollNumber = "") =>
    call<BookletState>("POST", `/exams/${examId}/booklets`, undefined, fd({ booklet_id: bookletId, file: f, roll_number: rollNumber })),
  setRollNumber: (id: number, roll_number: string) => call<BookletState>("PATCH", `/booklets/${id}`, { roll_number }),
  rotatePage: (id: number, page: number, revision: number, degrees: number) => call<BookletState>("POST", `/booklets/${id}/pages/${page}/rotate`, { revision, degrees }),
  requestRescan: (id: number, page_no: number, reason: string) => call<RescanRequest>("POST", `/booklets/${id}/rescan-requests`, { page_no, reason }),
  rescanRequests: (status: "open" | "done" = "open") => call<RescanRequest[]>("GET", `/rescan-requests?status=${status}`),
  publish: (id: number) => call<BookletSummary>("POST", `/booklets/${id}/publish`),
  returnToTeacher: (id: number, reason: string) => call<BookletSummary>("POST", `/booklets/${id}/return`, { reason }),
  booklet: (id: number) => call<BookletState>("GET", `/booklets/${id}`),
  confirmBlankPage: (id: number, page: number) => call<BookletState>("POST", `/booklets/${id}/pages/${page}/blank`),
  rescan: (id: number, page: number, reason: string, f: File) =>
    call<BookletState>("POST", `/booklets/${id}/pages/${page}/rescan`, undefined, fd({ reason, file: f })),
  release: (id: number) => call<BookletState>("POST", `/booklets/${id}/release`),
  startMarking: (id: number) => call<BookletState>("POST", `/booklets/${id}/start-marking`),

  workspace: (id: number) => call<Workspace>("GET", `/booklets/${id}/workspace`),
  addRegion: (id: number, b: { page_no: number; revision: number; x: number; y: number; w: number; h: number; question_id: string; option_id: string; expected_revision: number; view_sha?: string }) =>
    call<Workspace>("POST", `/booklets/${id}/regions`, { ...b, op_id: opId() }),
  removeRegion: (rid: number, reason: string) => call<Workspace>("POST", `/regions/${rid}/remove`, { reason }),
  transcribe: (rid: number, text: string) => call<Workspace>("POST", `/regions/${rid}/transcription`, { text }),
  machineReading: (rid: number) => call<{ text: string; confidence: number | null; model: string; latex?: string; status: string }>("POST", `/regions/${rid}/machine-reading`),
  decide: (id: number, b: { question_id: string; option_id: string; step_id: string; decision: Decision; reason?: string; expected_revision: number }) =>
    call<Workspace>("POST", `/booklets/${id}/steps`, { reason: "", ...b, op_id: opId() }),
  questionBlank: (id: number, q: string, rev: number) => call<Workspace>("POST", `/booklets/${id}/questions/${q}/blank`, { op_id: opId(), expected_revision: rev }),
  refer: (id: number, q: string, reason: string, rev: number) => call<Workspace>("POST", `/booklets/${id}/questions/${q}/refer`, { op_id: opId(), reason, expected_revision: rev }),
  resolve: (id: number, q: string, note: string, rev: number) => call<Workspace>("POST", `/booklets/${id}/questions/${q}/resolve`, { op_id: opId(), note, expected_revision: rev }),
  notCounted: (id: number, q: string, reason: string, counted: boolean, rev: number) => call<Workspace>("POST", `/booklets/${id}/questions/${encodeURIComponent(q)}/not-counted`, { op_id: opId(), reason, counted, expected_revision: rev }),
  adjudicateOption: (id: number, q: string, option_id: string, note: string, rev: number) =>
    call<Workspace>("POST", `/booklets/${id}/questions/${q}/adjudicate-option`, { op_id: opId(), option_id, note, expected_revision: rev }),
  signoff: (id: number, r: Result) => call<{ receipt_token: string; total: string }>("POST", `/booklets/${id}/signoff`, { scheme_fingerprint: r.scheme_fingerprint, questions: r.questions }),
  report: (id: number) => call<Report>("GET", `/booklets/${id}/report`),
  proposals: (id: number) => call<Proposal[]>("GET", `/booklets/${id}/proposals`),
  machineReview: (id: number) => call<MachineReview>("GET", `/booklets/${id}/machine-review`),
  autoScore: (id: number) => call<MachineReview>("POST", `/booklets/${id}/auto-score`),
  machineDecide: (mid: number, decision: Decision, reason = "", view_sha?: string) => call<MachineReview>("POST", `/machine-scores/${mid}/decide`, { decision, reason, view_sha }),
  approveConfident: (id: number, pages: PageImageRef[]) => call<MachineReview>("POST", `/booklets/${id}/approve-confident`, { pages }),
  setThreshold: (eid: number, threshold: number) => call<Exam>("PUT", `/exams/${eid}/review-threshold`, { threshold }),
  setReader: (eid: number, reader: Reader) => call<Exam>("PUT", `/exams/${eid}/reader`, { reader }),
  result: (id: number) => call<Result>("GET", `/booklets/${id}/result`),
  aiEvaluate: (id: number) => call<Proposal[]>("POST", `/booklets/${id}/ai-evaluate`),
  remark: (id: number, q: string, text: string) => call<Workspace>("POST", `/booklets/${id}/questions/${q}/remark`, { text }),
  markQuestion: (b: TryQuestion) => call<TryResult>("POST", "/mark-question", b),
  audit: (bookletId?: string) => call<{ verified: boolean; count: number; entries: AuditEntry[] }>("GET", `/audit${bookletId ? `?booklet_id=${encodeURIComponent(bookletId)}` : ""}`),

  // Answer Sheet Tester (trial; the routes exist only when the server setting is on)
  tester: () => call<TesterState>("GET", "/sheet-tester"),
  testerUpload: (file: File) => call<TesterState>("POST", "/sheet-tester/sheet", undefined, fd({ file })),
  testerPaper: (kind: "paper" | "scheme", file: File) => call<TesterState>("POST", `/sheet-tester/${kind}/file`, undefined, fd({ file })),
  testerQuestion: (id: string, marks: string, expected: string) => call<TesterState>("PUT", `/sheet-tester/questions/${encodeURIComponent(id)}`, { marks, expected }),
  testerNumber: (answer: string, question: string | null) => call<TesterState>("PUT", `/sheet-tester/answers/${answer}`, { question }),
  testerSuggest: (subject: "maths" | "english", answer: string | null) => call<TesterState>("POST", "/sheet-tester/suggest", { subject, answer }),
  testerTurn: (page: number, degrees: number) => call<TesterState>("POST", `/sheet-tester/pages/${page}/turn`, { degrees }),
  testerRun: (subject: "maths" | "english") => call<TesterState>("POST", "/sheet-tester/run", { subject }),
  testerCancel: () => call<TesterState>("POST", "/sheet-tester/cancel"),
  testerClear: () => call<TesterState>("DELETE", "/sheet-tester"),

  // Files need the Authorization header, so they are fetched as blobs and shown via object URLs.
  // A reference starting with "/" is an API path; anything else is the sha of a stored file.
  fileUrl: async (ref: string): Promise<string> => {
    const res = await fetch(`/api${ref.startsWith("/") ? ref : `/files/${ref}`}`, { headers: { Authorization: `Bearer ${session.token}` } });
    if (!res.ok) throw new ApiError(res.status, res.statusText);
    return URL.createObjectURL(await res.blob());
  },
};

async function download(path: string, fallback: string): Promise<void> {
  const res = await fetch(`/api${path}`, { headers: { Authorization: `Bearer ${session.token}` } });
  if (!res.ok) { let d: unknown = res.statusText; try { d = (await res.json()).detail; } catch { /* */ } throw new ApiError(res.status, d); }
  const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? fallback;
  const a = document.createElement("a"); a.href = URL.createObjectURL(await res.blob()); a.download = name; a.click();
}

function fd(fields: Record<string, string | File>): FormData {
  const f = new FormData();
  for (const [k, v] of Object.entries(fields)) f.append(k, v);
  return f;
}
