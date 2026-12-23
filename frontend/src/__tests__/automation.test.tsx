import { afterEach, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { ReactNode } from "react";
import { api, ApiError, type Exam, type Role, type Workspace } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import ExamPage from "../pages/ExamPage";
import MarkingPage from "../pages/MarkingPage";
import { workspace } from "./fixtures";

afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); sessionStorage.clear(); });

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
    ] } }, service_ms: 275, timed_runs: 1, marking: [] },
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
  // The resolved question stays open until the teacher moves on or toggles the filter.
  expect(await screen.findByRole("checkbox", { name: "Referred only (0)" })).toBeChecked();
  expect(screen.getByRole("button", { name: "Q21" })).toHaveAttribute("aria-current", "true");
  expect(screen.queryByRole("button", { name: "Q22" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Previous/ })).toBeDisabled();
  expect(screen.getByRole("button", { name: /Save & next/ })).toBeDisabled();
  await userEvent.click(screen.getByRole("checkbox", { name: "Referred only (0)" }));
  await userEvent.click(screen.getByRole("checkbox", { name: "Referred only (0)" }));
  expect(screen.getByText("No questions are currently referred.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Show all questions" }));
  expect(screen.getByRole("button", { name: "Q22" })).toBeInTheDocument();
});

it("keeps a resolved referral open for marking until the teacher moves on", async () => {
  const base = workspace();
  const [q21, q22] = base.scheme.questions;
  const scheme = { ...base.scheme, questions: [q21, q22, { ...q22, id: "Q23" }] };
  const snapshot = (q21State: "referred" | "pending") => workspace({
    scheme,
    revisions: { Q21: 3, Q22: 0, Q23: 1 },
    referred: q21State === "referred" ? { Q21: "Unreadable", Q23: "Unreadable" } : { Q23: "Unreadable" },
    regions: [{ id: 1, question_id: "Q21", option_id: "A", page_no: 1, revision: 1, box: [0, 0, 1, 1],
      stale: false, removed: false, transcription: null, machine_reading: null }],
    result: { ...base.result, unresolved: ["Q21", "Q22", "Q23"], questions: {
      Q21: { ...base.result.questions.Q21, state: q21State },
      Q22: base.result.questions.Q22,
      Q23: { ...base.result.questions.Q22, question_id: "Q23", state: "referred" },
    } },
  });
  vi.spyOn(api, "workspace").mockResolvedValue(snapshot("referred"));
  vi.spyOn(api, "suggestions").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ ok: true, machine_reading: "off" });
  vi.spyOn(api, "resolve").mockResolvedValue(snapshot("pending"));
  const decide = vi.spyOn(api, "decide").mockResolvedValue(snapshot("pending"));
  vi.spyOn(window, "prompt").mockReturnValue("Readable on review");
  renderRoute("teacher", "/booklets/7/mark", <MarkingPage />);
  const award = () => screen.getAllByRole("button", { name: /✓ Award/ })[0];

  await userEvent.click(await screen.findByRole("checkbox", { name: "Referred only (2)" }));
  expect(award()).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "Resolve flag" }));
  expect(await screen.findByRole("checkbox", { name: "Referred only (1)" })).toBeChecked();
  expect(screen.getByRole("button", { name: "Q21" })).toHaveAttribute("aria-current", "true");
  expect(award()).toBeEnabled();

  await userEvent.click(award());
  expect(decide).toHaveBeenCalledWith(7, expect.objectContaining({ question_id: "Q21", step_id: "A1" }));
  expect(screen.getByRole("button", { name: "Q21" })).toHaveAttribute("aria-current", "true");

  await userEvent.click(screen.getByRole("button", { name: /Save & next/ }));
  expect(screen.getByRole("button", { name: "Q23" })).toHaveAttribute("aria-current", "true");
  expect(screen.queryByRole("button", { name: "Q21" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Q22" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Previous/ })).toBeDisabled();
});

function mockApi(w: Workspace) {
  vi.spyOn(api, "workspace").mockResolvedValue(w);
  vi.spyOn(api, "suggestions").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ ok: true, machine_reading: "off" });
}

it("starts from the first option when the filter moves to another OR question, else keeps the choice", async () => {
  const base = workspace();
  const [q21, q22] = base.scheme.questions;
  mockApi(workspace({
    scheme: { ...base.scheme, questions: [q21, q22, { ...q21, id: "Q23" }] },
    revisions: { Q21: 3, Q22: 0, Q23: 1 },
    result: { ...base.result, questions: {
      ...base.result.questions, Q23: { ...base.result.questions.Q21, question_id: "Q23", state: "referred" },
    } },
  }));
  renderRoute("teacher", "/booklets/7/mark", <MarkingPage />);
  const option = () => screen.getByRole("combobox", { name: "Option for region" });
  const filter = () => screen.getByRole("checkbox", { name: "Referred only (1)" });

  await screen.findByRole("button", { name: "Q23" });
  await userEvent.selectOptions(option(), "B");
  await userEvent.click(filter());
  expect(screen.getByRole("button", { name: "Q23" })).toHaveAttribute("aria-current", "true");
  expect(option()).toHaveValue("A");

  await userEvent.click(filter());
  await userEvent.selectOptions(option(), "B");
  await userEvent.click(filter());
  expect(option()).toHaveValue("B");
});

it("keeps shortcuts working on a focused checkbox but not while typing", async () => {
  const w = workspace();
  w.result.questions.Q21.state = "referred";
  w.result.questions.Q22.state = "referred";
  mockApi(w);
  renderRoute("teacher", "/booklets/7/mark", <MarkingPage />);
  const current = (name: string) => expect(screen.getByRole("button", { name })).toHaveAttribute("aria-current", "true");

  const filter = await screen.findByRole("checkbox", { name: "Referred only (2)" });
  await userEvent.click(filter);
  expect(filter).toHaveFocus();
  await userEvent.keyboard("n");
  current("Q22");
  await userEvent.keyboard("p");
  current("Q21");
  await userEvent.type(screen.getByRole("textbox"), "n");
  current("Q21");
  screen.getByRole("combobox", { name: "Option for region" }).focus();
  await userEvent.keyboard("n");
  current("Q21");
  filter.focus();
  await userEvent.keyboard(" ");
  expect(filter).not.toBeChecked();
});

it("shows only queued suggestions, evidence on a referred question and long compute times", async () => {
  const w = workspace({ automation: { questions: { Q22: { reason: "Matched", steps: [
    { step_id: "S1", evidence: "Visible calculation", awarded: "1" },
  ] } }, service_ms: 1_200_000, timed_runs: 1, marking: [] } });
  w.result.questions.Q22.state = "referred";
  mockApi(w);
  const suggestion = (id: number, question_id: string, page_no: number) => ({
    id, question_id, page_no, revision: 1, box: [0, 0, 1, 1] as [number, number, number, number], evidence: "Q", status: "open" as const, decided_by: null, region_id: null,
  });
  vi.spyOn(api, "suggestions").mockResolvedValue([suggestion(1, "Q21", 3), suggestion(2, "Q22", 2)]);
  renderRoute("teacher", "/booklets/7/mark", <MarkingPage />);

  expect(await screen.findByText("20 min 0 s · 1 run")).toBeInTheDocument();
  expect(screen.getByText(/2 suggested region/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("checkbox", { name: "Referred only (1)" }));
  expect(screen.getByText(/1 suggested region/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "3" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "2" })).toBeInTheDocument();
  expect(screen.getByText("AI decisions")).toBeInTheDocument();
});

it.each([false, true])("ignores the award shortcuts while a question is referred (filter %s)", async (filtered) => {
  const base = workspace();
  const snapshot = (state: "referred" | "pending") => workspace({
    referred: state === "referred" ? { Q21: "Unreadable", Q22: "Unreadable" } : { Q22: "Unreadable" },
    result: { ...base.result, questions: {
      Q21: { ...base.result.questions.Q21, state },
      Q22: { ...base.result.questions.Q22, state: "referred" },
    } },
  });
  mockApi(snapshot("referred"));
  vi.spyOn(api, "resolve").mockResolvedValue(snapshot("pending"));
  const decide = vi.spyOn(api, "decide").mockResolvedValue(snapshot("pending"));
  vi.spyOn(window, "prompt").mockReturnValue("Readable on review");
  renderRoute("teacher", "/booklets/7/mark", <MarkingPage />);
  const current = (name: string) => expect(screen.getByRole("button", { name })).toHaveAttribute("aria-current", "true");

  const filter = await screen.findByRole("checkbox", { name: "Referred only (2)" });
  if (filtered) await userEvent.click(filter);
  await userEvent.keyboard("ax");
  expect(decide).not.toHaveBeenCalled();
  await userEvent.keyboard("n");
  current("Q22");
  await userEvent.keyboard("p");
  current("Q21");

  await userEvent.click(screen.getByRole("button", { name: "Resolve flag" }));
  await screen.findByRole("checkbox", { name: "Referred only (1)" });
  await userEvent.keyboard("a");
  expect(decide).toHaveBeenLastCalledWith(7, expect.objectContaining({ question_id: "Q21", decision: "award" }));
  await userEvent.keyboard("x");
  expect(decide).toHaveBeenLastCalledWith(7, expect.objectContaining({ question_id: "Q21", decision: "no_award" }));
  expect(decide).toHaveBeenCalledTimes(2);
});

const region = (transcription: string | null) => ({
  id: 1, question_id: "Q21", option_id: "A", page_no: 1, revision: 1, box: [0, 0, 1, 1] as [number, number, number, number],
  stale: false, removed: false, transcription, machine_reading: null,
});
const answer = () => screen.getByPlaceholderText(/Type exactly what is written/);
const openQuestion = (name: string) => userEvent.click(screen.getByRole("button", { name }));
const leaveAndReturn = async () => { await openQuestion("Q22"); await openQuestion("Q21"); };
const confirmText = () => userEvent.click(screen.getByRole("button", { name: "Confirm transcription" }));

async function openRegion(transcription: string | null = null) {
  mockApi(workspace({ regions: [region(transcription)] }));
  const transcribe = vi.spyOn(api, "transcribe");
  renderRoute("teacher", "/booklets/7/mark", <MarkingPage />);
  await screen.findByRole("button", { name: "Q21" });
  return transcribe;
}

it("keeps unconfirmed text while the panel is away", async () => {
  const transcribe = await openRegion();
  await userEvent.type(answer(), "x = 2");

  await userEvent.click(screen.getByRole("checkbox", { name: "Referred only (0)" }));
  expect(screen.getByText("No questions are currently referred.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("checkbox", { name: "Referred only (0)" }));
  expect(answer()).toHaveValue("x = 2");

  await leaveAndReturn();
  expect(answer()).toHaveValue("x = 2");
  expect(screen.queryByText(/confirmed text changed while you were typing/)).not.toBeInTheDocument();
  expect(transcribe).not.toHaveBeenCalled();
});

it("drops the draft once confirmed, so later confirmed text is never hidden", async () => {
  const transcribe = await openRegion("x = 1");
  transcribe.mockResolvedValue(workspace({ regions: [region("x = 2")] }));
  // A rejected flag reloads the workspace, standing in for a change made elsewhere.
  vi.spyOn(api, "refer").mockRejectedValue(new ApiError(409, "Changed"));
  vi.spyOn(window, "prompt").mockReturnValue("check this");
  const reload = async (transcription: string) => {
    vi.mocked(api.workspace).mockResolvedValue(workspace({ regions: [region(transcription)] }));
    await userEvent.click(screen.getByRole("button", { name: "Flag question" }));
    await screen.findByText(transcription, { selector: "textarea" });
  };
  await userEvent.clear(answer());
  await userEvent.type(answer(), "x = 2");
  await confirmText();
  await leaveAndReturn();
  expect(answer()).toHaveValue("x = 2");
  expect(screen.getByRole("button", { name: "Confirm transcription" })).toBeDisabled();

  // Typed away and back to the confirmed value.
  await userEvent.type(answer(), "0{Backspace}");
  await reload("x = 3");

  // A draft that a later confirmation caught up with.
  await userEvent.type(answer(), "4");
  await reload("x = 34");
  await reload("x = 5");
});

it("keeps the typed text when confirming fails and the page reloads", async () => {
  const transcribe = await openRegion();
  transcribe.mockRejectedValue(new ApiError(409, "Changed"));
  vi.mocked(api.workspace).mockResolvedValue(workspace({ regions: [region("someone else")] }));
  await userEvent.type(answer(), "x = 2");
  await confirmText();
  expect(await screen.findByText(/reloaded the latest version/)).toBeInTheDocument();
  expect(answer()).toHaveValue("x = 2");
  await leaveAndReturn();
  expect(answer()).toHaveValue("x = 2");
  expect(screen.getByText(/confirmed text changed while you were typing/)).toHaveTextContent("someone else");
  await userEvent.click(screen.getByRole("button", { name: "Use the confirmed text" }));
  expect(answer()).toHaveValue("someone else");
  expect(screen.queryByText(/confirmed text changed while you were typing/)).not.toBeInTheDocument();
});

const busy = (marking: string[], over: Partial<Workspace> = {}) =>
  workspace({ automation: { questions: {}, service_ms: null, timed_runs: 0, marking }, ...over });
const tick = () => act(() => vi.advanceTimersByTimeAsync(2000));

it("shows Marking…, keeps typed text while polling, survives a failed poll and then stops", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  mockApi(busy(["Q21"]));
  const load = vi.mocked(api.workspace);
  renderRoute("teacher", "/booklets/7/mark", <MarkingPage />);
  expect(await screen.findByRole("status")).toHaveTextContent("Marking…");
  expect(screen.getByRole("button", { name: "Q21, marking" })).toBeInTheDocument();
  await userEvent.setup({ advanceTimers: vi.advanceTimersByTimeAsync }).type(screen.getByRole("textbox"), "half typed");

  load.mockRejectedValueOnce(new Error("offline"));
  await tick();
  expect(screen.queryByText("offline")).not.toBeInTheDocument();
  load.mockResolvedValue(busy([]));
  await tick();
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Q21" })).toHaveAttribute("aria-current", "true");
  expect(screen.getByRole("textbox")).toHaveValue("half typed");
  const calls = load.mock.calls.length;
  await tick();
  expect(load).toHaveBeenCalledTimes(calls);
});

it("discards a poll that a teacher action overtook", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  mockApi(busy(["Q21"]));
  let answer!: (w: Workspace) => void;
  renderRoute("teacher", "/booklets/7/mark", <MarkingPage />);
  await screen.findByRole("status");
  vi.mocked(api.workspace).mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
  await tick();                                       // this poll stays in flight
  vi.spyOn(api, "questionBlank").mockResolvedValue(busy([], { blank_confirmed: ["Q21"] }));
  vi.spyOn(window, "confirm").mockReturnValue(true);
  await userEvent.setup({ advanceTimers: vi.advanceTimersByTimeAsync }).click(screen.getByRole("button", { name: "Confirm not attempted" }));
  await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
  await act(async () => answer(busy(["Q21"])));       // older than the action: ignored
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
});

it("discards a poll that started during an action and answered before its suggestions", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  mockApi(busy(["Q21"]));
  let finishAction!: (w: Workspace) => void;
  let answerPoll!: (w: Workspace) => void;
  vi.spyOn(api, "questionBlank").mockReturnValue(new Promise((resolve) => { finishAction = resolve; }));
  vi.spyOn(window, "confirm").mockReturnValue(true);
  renderRoute("teacher", "/booklets/7/mark", <MarkingPage />);
  await screen.findByRole("status");
  await userEvent.setup({ advanceTimers: vi.advanceTimersByTimeAsync }).click(screen.getByRole("button", { name: "Confirm not attempted" }));
  vi.mocked(api.workspace).mockReturnValueOnce(new Promise((resolve) => { answerPoll = resolve; }));
  await tick();                                       // starts after the action did
  vi.mocked(api.suggestions).mockReturnValue(new Promise(() => {}));
  await act(async () => finishAction(busy(["Q21"])));
  await act(async () => answerPoll(busy([])));        // older than the action's answer: ignored
  expect(screen.getByRole("status")).toHaveTextContent("Marking…");
});

it("sends the image it is showing with a drawn region, and ignores a drag while the next image loads", async () => {
  const page = { page_no: 1, revision: 1, sha256: "a".repeat(64), view_sha: "b".repeat(64), blank_suspected: false,
    reason: "", current: true, booklet_id: "BK0001" };
  const w = workspace();
  w.booklet.pages = [page];
  const turned = { ...w, booklet: { ...w.booklet, pages: [{ ...page, view_sha: "c".repeat(64) }] } };
  vi.spyOn(api, "workspace").mockResolvedValueOnce(w).mockResolvedValue(turned);
  vi.spyOn(api, "suggestions").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ ok: true, machine_reading: "off" });
  vi.spyOn(api, "fileUrl").mockImplementation((sha) => sha === page.view_sha ? Promise.resolve("blob:first") : new Promise(() => {}));
  const add = vi.spyOn(api, "addRegion").mockRejectedValue(new ApiError(409, "this page was turned since your screen loaded"));
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({ left: 0, top: 0, width: 100, height: 100 } as DOMRect);
  Element.prototype.setPointerCapture = () => {};
  renderRoute("teacher", "/booklets/7/marking", <MarkingPage />);
  const image = await screen.findByRole("img", { name: "Page 1" });
  const surface = image.parentElement!;
  const drag = () => {
    for (const [type, at] of [["pointerdown", 10], ["pointermove", 60], ["pointerup", 60]] as const)
      fireEvent(surface, new MouseEvent(type, { bubbles: true, clientX: at, clientY: at }));
  };
  await userEvent.click(screen.getByRole("button", { name: "Mark region for Q21" }));
  drag();
  await waitFor(() => expect(add).toHaveBeenCalledWith(7, expect.objectContaining({ view_sha: page.view_sha })));
  expect(await screen.findByText(/this page was turned .* reloaded the latest version/)).toBeInTheDocument();
  expect(screen.queryByRole("img", { name: "Page 1" })).not.toBeInTheDocument();    // not the old scan under the new name
  await userEvent.click(screen.getByRole("button", { name: "Mark region for Q21" }));
  drag();
  expect(add).toHaveBeenCalledTimes(1);
  expect(screen.getByText("Loading the page image…")).toBeInTheDocument();
  expect(screen.queryByText(/Drag on the page/)).not.toBeInTheDocument();
});

it("drops a drag when the page is turned before the pointer is released", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const page = { page_no: 1, revision: 1, sha256: "a".repeat(64), view_sha: "d".repeat(64), blank_suspected: false,
    reason: "", current: true, booklet_id: "BK0001" };
  const w = busy(["Q21"]);
  w.booklet.pages = [page];
  const turned = { ...w, booklet: { ...w.booklet, pages: [{ ...page, view_sha: "e".repeat(64) }] } };
  vi.spyOn(api, "workspace").mockResolvedValueOnce(w).mockResolvedValue(turned);
  vi.spyOn(api, "suggestions").mockResolvedValue([]);
  vi.spyOn(api, "health").mockResolvedValue({ ok: true, machine_reading: "off" });
  vi.spyOn(api, "fileUrl").mockImplementation(async (sha) => `blob:${sha[0]}`);
  const add = vi.spyOn(api, "addRegion").mockResolvedValue(turned);
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({ left: 0, top: 0, width: 100, height: 100 } as DOMRect);
  Element.prototype.setPointerCapture = () => {};
  renderRoute("teacher", "/booklets/7/marking", <MarkingPage />);
  const surface = (await screen.findByRole("img", { name: "Page 1" })).parentElement!;
  const pointer = (type: string, at: number) =>
    fireEvent(surface, new MouseEvent(type, { bubbles: true, clientX: at, clientY: at }));
  await userEvent.setup({ advanceTimers: vi.advanceTimersByTimeAsync }).click(screen.getByRole("button", { name: "Mark region for Q21" }));
  pointer("pointerdown", 10);
  pointer("pointermove", 60);
  expect(surface.querySelector(".border-dashed")).toBeInTheDocument();
  await tick();                                       // the poll brings the turned page, and its image loads
  await waitFor(() => expect(screen.getByRole("img", { name: "Page 1" })).toHaveAttribute("src", "blob:e"));
  expect(surface.querySelector(".border-dashed")).not.toBeInTheDocument();
  pointer("pointerup", 60);
  expect(add).not.toHaveBeenCalled();
  pointer("pointerdown", 10);
  pointer("pointermove", 60);
  pointer("pointerup", 60);
  expect(add).toHaveBeenCalledWith(7, expect.objectContaining({ view_sha: "e".repeat(64) }));
});
