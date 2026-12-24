import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "../lib/auth";
import Layout from "../components/Layout";
import SheetTesterPage from "../pages/SheetTesterPage";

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
    if (init?.method === "DELETE") return new Response(JSON.stringify({ models, busy: false, sheet: null }));
    return new Response(JSON.stringify(state), { status });
  }));
}
const page = () => render(<AuthProvider><SheetTesterPage /></AuthProvider>);

describe("Answer Sheet Tester", () => {
  it("links each question to its box, and each box to its question", async () => {
    serve({ models, busy: false, sheet }); page();
    expect(await screen.findByText("Trial: suggestions, not marks")).toBeInTheDocument();
    const box = await screen.findByRole("button", { name: /^Answer 1\. finding confidence 80%/ });
    await userEvent.click(box);
    expect(screen.getByRole("button", { name: /^Answer 1 · page 1/ })).toHaveAttribute("aria-current", "true");
    await userEvent.click(screen.getByRole("button", { name: /^Answer 2 · page 2/ }));
    expect(await screen.findByRole("button", { name: /^Answer 2\. finding/ })).toHaveAttribute("aria-pressed", "true");
  });
  it("switches box types off one by one", async () => {
    serve({ models, busy: false, sheet }); page();
    await screen.findByRole("button", { name: /^Evidence\. in answer 1, not matched/ });
    await userEvent.click(screen.getByLabelText(/Evidence, not matched/));
    expect(screen.queryByRole("button", { name: /^Evidence\./ })).toBeNull();
    expect(screen.getByRole("button", { name: /^Answer 1\./ })).toBeInTheDocument();
  });
  it("names a missing model and still lets the user upload", async () => {
    serve({ models: [{ name: "Answer finder", problem: "file not found" }, models[1]], busy: false, sheet: null }); page();
    expect(await screen.findByText(/Answer finder \(file not found\)/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Answer sheet/)).toBeEnabled();
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
  });
  it("never presents an empty result as 0 marks, and clears everything", async () => {
    serve({ models, busy: false, sheet: { ...sheet, pages: [{ ...sheet.pages[1], boxes: [] }] } }); page();
    expect(await screen.findByText(/does not mean the sheet is blank or worth 0/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Clear all" }));
    expect(await screen.findByText(/Upload an answer sheet to start/)).toBeInTheDocument();
    expect(calls).toContain("DELETE /api/sheet-tester");
    expect(URL.revokeObjectURL).toHaveBeenCalled();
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
