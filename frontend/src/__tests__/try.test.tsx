import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthProvider } from "../lib/auth";
import TryQuestionPage, { totalMarks } from "../pages/TryQuestionPage";

const auto = {
  question_id: "TRY", marks: "1", suggested_marks: null, max_marks: "1", confidence: 0.996, route: "auto", reason: "one clear correct letter",
  steps: [{ step: "S1", awarded: "1", suggested: null, evidence_text: "(B)", confidence: 0.996, box: null }],
  model: "m", model_version: "v", threshold: 0.6, timings: {}, lines_read: [{ text: "(B)", confidence: 0.996 }], provisional: true,
};
const photo = () => new File(["x"], "a.png", { type: "image/png" });
let sent: Record<string, unknown>[] = [];

beforeEach(() => { sent = []; URL.createObjectURL = vi.fn(() => "blob:x"); URL.revokeObjectURL = vi.fn(); });
afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); });

async function open(role = "teacher", answer: unknown = auto, status = 200) {
  sessionStorage.setItem("karma.token", "tok");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/me") return new Response(JSON.stringify({ username: role, display_name: role, role }), { status: 200 });
    sent.push(JSON.parse(String(init?.body)));
    return new Response(JSON.stringify(answer), { status });
  }));
  render(<AuthProvider><TryQuestionPage /></AuthProvider>);
  if (role !== "scanner") await screen.findByRole("heading", { name: "Try one question" });
}

async function mark() {
  await userEvent.upload(screen.getByLabelText(/Photo of the answer/), photo());
  await userEvent.click(screen.getByRole("button", { name: "Mark this answer" }));
}

describe("Try one question", () => {
  it("sends the prepared example and shows the mark and what was read", async () => {
    await open();
    expect(screen.getByRole("button", { name: "Mark this answer" })).toBeDisabled();
    await mark();
    expect(await screen.findByText("Marked by Rubrica")).toBeInTheDocument();
    expect(screen.getByText("Confidence 99.60%")).toBeInTheDocument();
    expect(screen.getAllByText("(B)")).toHaveLength(2);
    expect(sent[0]).toMatchObject({ max_marks: "1", answer_image: btoa("x"), steps: [{ id: "S1", kind: "mcq", accepted: ["B", "23"] }] });
  });
  it("shows a suggestion as advice and never as a mark", async () => {
    await open("teacher", { ...auto, route: "teacher", marks: null, suggested_marks: "1", max_marks: "2" });
    await mark();
    expect(await screen.findByText("Goes to a teacher")).toBeInTheDocument();
    expect(screen.getByText(/Suggested for the teacher: 1 \/ 2\. This is not a mark\./)).toBeInTheDocument();
    expect(screen.queryByText("Marked by Rubrica")).toBeNull();
  });
  it("clears the result when the question changes", async () => {
    await open();
    await mark();
    await screen.findByText("Marked by Rubrica");
    await userEvent.type(screen.getByLabelText("Question"), "!");
    expect(screen.queryByText("Marked by Rubrica")).toBeNull();
  });
  it("shows the server's message when the reader is busy", async () => {
    await open("teacher", { detail: "another answer is being marked; try again shortly" }, 503);
    await mark();
    expect(await screen.findByRole("alert")).toHaveTextContent("another answer is being marked");
    await userEvent.type(screen.getByLabelText("Question"), "!");
    expect(screen.queryByRole("alert")).toBeNull();
  });
  it("shows student text as text, not as HTML", async () => {
    await open("teacher", { ...auto, lines_read: [{ text: "<img src=x>", confidence: 0.5 }, { text: "\\[=17.5m\\]", confidence: 0.9 }] });
    await mark();
    expect(await screen.findByText("<img src=x>")).toBeInTheDocument();
    expect(screen.getByText("=17.5m")).toBeInTheDocument();
  });
  it("is closed to scanners", async () => {
    await open("scanner");
    expect(await screen.findByText(/Only teachers and administrators/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark this answer" })).toBeNull();
  });
  it("adds marks exactly and refuses anything else", () => {
    expect(totalMarks(["1", "0.5", "1/2"])).toBe("2");
    expect(totalMarks(["1/3", "1"])).toBe("4/3");
    expect(totalMarks(Array(6).fill("1/999"))).toBe("2/333");
    for (const bad of ["", "0", "1/0", "1e9", "-1"]) expect(totalMarks([bad])).toBeNull();
  });
});
