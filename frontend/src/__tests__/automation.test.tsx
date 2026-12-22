import { afterEach, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { ReactNode } from "react";
import { api, type Exam, type Role } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import ExamPage from "../pages/ExamPage";
import MarkingPage from "../pages/MarkingPage";
import { workspace } from "./fixtures";

afterEach(() => { vi.restoreAllMocks(); sessionStorage.clear(); });

function renderRoute(role: Role, path: string, page: ReactNode) {
  sessionStorage.setItem("karma.token", "test-token");
  vi.spyOn(api, "me").mockResolvedValue({ username: role, display_name: role, role });
  render(<AuthProvider><MemoryRouter initialEntries={[path]}><Routes>
    <Route path={path.replace(/\/\d+/, "/:id")} element={page} />
  </Routes></MemoryRouter></AuthProvider>);
}

it.each(["admin", "teacher"] as const)("shows the exam auto-mark control only for admins (%s)", async (role) => {
  let exam: Exam = { id: 1, set_id: "X", title: "Maths", expected_pages: 2, question_paper_sha: null,
    scheme_pdf_sha: null, scheme_text_chars: 0, auto_mark: false };
  vi.spyOn(api, "exam").mockImplementation(async () => exam);
  vi.spyOn(api, "examDocuments").mockResolvedValue([]);
  vi.spyOn(api, "schemeText").mockResolvedValue({ text: "" });
  const save = vi.spyOn(api, "editExam").mockImplementation(async (_, patch) => (exam = { ...exam, ...patch }));
  renderRoute(role, "/exams/1", <ExamPage />);
  expect(await screen.findByRole("heading", { name: "Maths · X" })).toBeInTheDocument();
  const label = "Auto-mark confirmed answer regions";
  if (role === "admin") {
    const toggle = await screen.findByRole("checkbox", { name: label });
    expect(toggle).not.toBeChecked();
    await userEvent.click(toggle);
    expect(save).toHaveBeenCalledWith(1, { auto_mark: true });
    await waitFor(() => expect(toggle).toBeChecked());
  } else {
    expect(screen.queryByRole("checkbox", { name: label })).not.toBeInTheDocument();
  }
});

it("shows active AI evidence and keeps teacher review within the referral queue", async () => {
  const w = workspace({
    automation: { questions: { Q22: { reason: "Matched the rubric", steps: [
      { step_id: "S1", evidence: "Visible calculation", awarded: "1" },
    ] } }, service_ms: 275, timed_runs: 1 },
    referred: { Q21: "Unreadable answer" },
  });
  w.result.questions.Q21.state = "referred";
  w.result.questions.Q22.state = "marked";
  w.result.questions.Q22.option_id = "A";
  w.result.unresolved = ["Q21"];
  const resolved = workspace({ ...w, referred: {} });
  resolved.result = { ...w.result, questions: { ...w.result.questions, Q21: { ...w.result.questions.Q21, state: "pending" } } };
  vi.spyOn(api, "workspace").mockResolvedValue(w);
  vi.spyOn(api, "suggestions").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ ok: true, machine_reading: "off" });
  vi.spyOn(api, "resolve").mockResolvedValue(resolved);
  vi.spyOn(window, "prompt").mockReturnValue("Readable on review");
  renderRoute("teacher", "/booklets/7/mark", <MarkingPage />);

  expect(await screen.findByText("1 of 2 questions")).toBeInTheDocument();
  expect(screen.getByText("0.275 s · 1 run")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Q22" }));
  await userEvent.click(screen.getByText("AI-marked"));
  expect(screen.getByText(/Visible calculation/)).toBeVisible();
  await userEvent.click(screen.getByRole("checkbox", { name: "Referred only (1)" }));
  expect(screen.queryByRole("button", { name: "Q22" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Save & next/ })).toBeDisabled();
  expect(screen.getByRole("button", { name: /Finalise & submit/ })).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "Resolve flag" }));
  expect(await screen.findByText("No questions are currently referred.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Show all questions" }));
  expect(screen.getByRole("button", { name: "Q22" })).toBeInTheDocument();
});
