import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "../lib/auth";
import Layout from "../components/Layout";
import SheetTesterPage from "../pages/SheetTesterPage";

const papers = { paper: null, scheme: null, questions: [] as unknown[] };
const models = [{ name: "Answer finder", problem: "" }, { name: "Evidence finder", problem: "" }];
const sheet = {
  id: "s1", status: "done", message: "Finished", done: 4, total: 4, problems: [], pages: [
    { page_no: 1, revision: 1, checked: true, boxes: [
      { id: "1-a1", kind: "answer", box: [0.1, 0.1, 0.5, 0.2], confidence: 0.8, answer: null },
      { id: "1-e1", kind: "evidence", box: [0.1, 0.1, 0.1, 0.1], confidence: 0.4, answer: "1-a1" }] },
    { page_no: 2, revision: 1, checked: true, boxes: [{ id: "2-a1", kind: "answer", box: [0.1, 0.1, 0.5, 0.2], confidence: 0.6, answer: null }] }],
};
let calls: string[] = [];

beforeEach(() => { calls = []; URL.createObjectURL = vi.fn(() => "blob:x"); URL.revokeObjectURL = vi.fn(); sessionStorage.setItem("karma.token", "tok"); });
afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); });

function serve(state: unknown, { status = 200, role = "teacher", on = true } = {}) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${url}`);
    if (url === "/api/me") return new Response(JSON.stringify({ username: role, display_name: role, role }));
    if (url === "/api/health") return new Response(JSON.stringify({ ok: true, capabilities: on ? { sheet_tester: "trial" } : {} }));
    if (url.includes("/image")) return new Response("png");
    if (init?.method === "DELETE") return new Response(JSON.stringify({ ...papers, models, busy: false, sheet: null }));
    return new Response(JSON.stringify(state), { status });
  }));
}
const page = () => render(<AuthProvider><SheetTesterPage /></AuthProvider>);

describe("Answer Sheet Tester", () => {
  it("links each question to its box, and each box to its question", async () => {
    serve({ ...papers, models, busy: false, sheet }); page();
    expect(await screen.findByText("Trial: suggestions, not marks")).toBeInTheDocument();
    const box = await screen.findByRole("button", { name: /^Box 1, no number\. finding confidence 80%/ });
    await userEvent.click(box);
    expect(screen.getByRole("button", { name: /^Box 1, no number · page 1/ })).toHaveAttribute("aria-current", "true");
    await userEvent.click(screen.getByRole("button", { name: /^Box 2, no number · page 2/ }));
    expect(await screen.findByRole("button", { name: /^Box 2, no number\. finding/ })).toHaveAttribute("aria-pressed", "true");
  });
  it("shows each marking point, says 'at least' for part marks and follows the scheme's subject", async () => {
    const at = { page_no: 1, box: [0.1, 0.1, 0.2, 0.05] };
    const suggestion = { marks: "1", partial: true, expected: "", read: [], reason: "1 of 2 marking points were seen.", confidence: null, model: "", points: [
      { text: "x + y = 90", marks: "1", state: "found", boxes: [at] }, { text: "x = 30", marks: "1", state: "missing", boxes: [] }] };
    const box = { ...sheet.pages[0].boxes[0], question: "Q30", question_from: "read", reading: "", reading_confidence: null, suggestion };
    const question = { id: "Q30", marks: "2", text: "", expected: "", options: [[]], finals: [], edited: false };
    const scheme_report = { subject: "english", questions: 1, parts: 1, pages: 1, pages_total: 1, marks: "2", printed_marks: null, problems: [], blocked: false };
    serve({ ...papers, scheme: "read", questions: [question], scheme_report, models, busy: false, sheet: { ...sheet, pages: [{ ...sheet.pages[0], boxes: [box] }] } }); page();
    expect(await screen.findByRole("button", { name: /^Point 1 ✓ 1/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "English" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: /^Answer 30 · page 1/ }));
    expect(screen.getByText(/Point 2 \(1\): not seen, please check/)).toBeInTheDocument();
    expect(screen.getByText("Suggested: at least 1 of 2")).toBeInTheDocument();
  });
  it("shows the numbers left of the margin in boxes of their own", async () => {
    const number = { id: "1-n1", kind: "number", box: [0.02, 0.1, 0.1, 0.03], confidence: 0.9, answer: null, text: "An814.", question: "Q14" };
    serve({ ...papers, models, busy: false, sheet: { ...sheet, pages: [{ ...sheet.pages[0], boxes: [number, { ...number, id: "1-n2", text: "ns", question: null }] }] } }); page();
    expect(await screen.findByRole("button", { name: /^No\. 14\. read as "An814\."/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^No\. \?\. read as "ns"/ })).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText(/left of the margin/));
    expect(screen.queryByRole("button", { name: /^No\. 14/ })).toBeNull();
  });
  it("switches box types off one by one", async () => {
    serve({ ...papers, models, busy: false, sheet }); page();
    await screen.findByRole("button", { name: /^Evidence\. in Box 1, no number, not matched/ });
    await userEvent.click(screen.getByLabelText(/Evidence, not matched/));
    expect(screen.queryByRole("button", { name: /^Evidence\./ })).toBeNull();
    expect(screen.getByRole("button", { name: /^Box 1, no number\./ })).toBeInTheDocument();
  });
  it("names a missing model and still lets the user upload", async () => {
    serve({ ...papers, models: [{ name: "Answer finder", problem: "file not found" }, models[1]], busy: false, sheet: null }); page();
    expect(await screen.findByText(/Answer finder \(file not found\)/)).toBeInTheDocument();
    expect(screen.getByLabelText(/handwritten booklet/)).toBeEnabled();
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
  });
  it("never presents an empty result as 0 marks, and clears everything", async () => {
    serve({ ...papers, models, busy: false, sheet: { ...sheet, pages: [{ ...sheet.pages[1], boxes: [] }] } }); page();
    expect(await screen.findByText(/does not mean the sheet is blank or worth 0/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Clear all" }));
    expect(await screen.findByText(/Upload the student's booklet to start/)).toBeInTheDocument();
    expect(calls).toContain("DELETE /api/sheet-tester");
    expect(URL.revokeObjectURL).toHaveBeenCalled();
  });
  it("has three upload places and sends each file to its own", async () => {
    serve({ ...papers, models, busy: false, sheet: null }); page();
    const file = new File(["x"], "a.pdf", { type: "application/pdf" });
    await vi.waitFor(() => expect(screen.getByLabelText(/Question paper/)).toBeEnabled());
    await userEvent.upload(screen.getByLabelText(/Question paper/), file);
    await userEvent.upload(screen.getByLabelText(/Answer scheme/), file);
    await userEvent.upload(screen.getByLabelText(/handwritten booklet/), file);
    expect(calls.filter((c) => c.startsWith("POST"))).toEqual(["POST /api/sheet-tester/paper/file", "POST /api/sheet-tester/scheme/file", "POST /api/sheet-tester/sheet"]);
  });
  it.each([["1", /Suggested: 1 of 1/], [null, /For the teacher. No marks suggested/]])("shows a suggestion of %s as advice, never as 0", async (marks, text) => {
    const answer = { ...sheet.pages[1].boxes[0], question: "Q5", question_from: "read", reading: "x = 5", reading_confidence: 0.9, suggestion: { marks, reason: "why", confidence: 0.8, read: [] } };
    serve({ ...papers, questions: [{ id: "Q5", marks: "1", text: "Solve it", expected: "5", edited: false, options: [] }], models, busy: false, sheet: { ...sheet, pages: [{ ...sheet.pages[1], boxes: [answer] }] } }); page();
    await userEvent.click(await screen.findByRole("button", { name: /^Answer 5 · page 2/ }));
    expect(screen.getByText(text)).toBeInTheDocument();
    expect(screen.getByText(/Please check it/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Expected answer/)).toHaveValue("5");
    expect(screen.queryByText(/Suggested: 0/)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Suggest marks" }));
    expect(calls).toContain("POST /api/sheet-tester/suggest");
  });
  it("says so when the setting is off, and refuses scanners", async () => {
    serve({ detail: "no such API endpoint" }, { status: 404 });
    const { unmount } = page();
    expect(await screen.findByText(/switched off/)).toBeInTheDocument();
    unmount();
    serve({}, { role: "scanner" }); page();
    expect(await screen.findByText(/Only teachers and administrators/)).toBeInTheDocument();
  });
  it.each([[true, "teacher", 1], [false, "teacher", 0], [true, "scanner", 0]])("menu link: setting %s, %s", async (on, role, n) => {
    serve({}, { on, role });
    render(<AuthProvider><MemoryRouter><Layout /></MemoryRouter></AuthProvider>);
    await screen.findByText(role, { exact: false, selector: "div" });
    await vi.waitFor(() => expect(screen.queryAllByRole("link", { name: /Answer Sheet Tester/ })).toHaveLength(n));
  });
});
