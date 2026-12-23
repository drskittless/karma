import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { marks, questionMarkText, STATE_LABEL } from "../lib/format";
import Marksheet from "../components/Marksheet";
import EvaluationPanel from "../components/EvaluationPanel";
import { ApiError, api } from "../lib/api";
import { report, workspace } from "./fixtures";

describe("format", () => {
  it("shows exact CBSE-style marks", () => {
    expect(marks("1/2")).toBe("½");
    expect(marks("3/2")).toBe("1½");
    expect(marks("3")).toBe("3");
    expect(marks(null)).toBe("—");
  });
  it("never shows a missing decision or a blank like an awarded zero", () => {
    expect(questionMarkText("marked", "0", "2")).toBe("0 / 2");
    expect(questionMarkText("confirmed_blank", "0", "2")).toBe("Blank — 0 / 2");
    expect(questionMarkText("pending", "0", "2")).toBe("— / 2");
    expect(questionMarkText("referred", "0", "2")).toBe("— / 2");
    expect(new Set(Object.values(STATE_LABEL)).size).toBe(5);
  });
  it("explains blocked exports from the API", () => {
    expect(new ApiError(409, { message: "export blocked", reasons: ["unresolved questions: ['Q22']"] }).message)
      .toBe("export blocked: unresolved questions: ['Q22']");
  });
  it("names the field in validation errors", () => {
    expect(new ApiError(422, [{ loc: ["body", "exam_date"], msg: "Value error, enter the date as DD/MM/YYYY or YYYY-MM-DD, e.g. 10/03/2027" }]).message)
      .toBe("exam date: enter the date as DD/MM/YYYY or YYYY-MM-DD, e.g. 10/03/2027");
  });
});

describe("Marksheet", () => {
  it("renders section bars, total and percentage, and a blank question as blank", () => {
    render(<Marksheet report={report} />);
    expect(screen.getByTestId("total")).toHaveTextContent("1½/2");
    expect(screen.getAllByText("75%").length).toBeGreaterThan(0);
    expect(screen.getByText("Blank — 0 / 1")).toBeInTheDocument();
    expect(screen.getAllByRole("meter")[0]).toHaveAttribute("aria-valuenow", "75");
  });
});

describe("EvaluationPanel", () => {
  beforeEach(() => vi.restoreAllMocks());

  const props = (ws = workspace()) => ({
    ws, question: ws.scheme.questions[0], canMark: true, canAdjudicate: false, canRead: false,
    onAct: vi.fn(async (f: () => Promise<unknown>) => { await f(); }), onSignoff: vi.fn(),
  });

  it("keeps AI suggestions off unless enabled and requires a region before any decision", () => {
    render(<EvaluationPanel {...props()} />);
    expect(screen.getByText(/not enabled for this examination/i)).toBeInTheDocument();
    expect(screen.getByText(/Draw the answer region/)).toBeInTheDocument();
    for (const b of screen.getAllByRole("button", { name: /Award/ })) expect(b).toBeDisabled();
    expect(screen.getByRole("button", { name: /Finalise & submit/i })).toBeDisabled();   // open questions block finalising
  });

  it("sends the decision with the revision the teacher saw", async () => {
    const ws = workspace({
      attempted: { Q21: ["A"] },
      regions: [{ id: 1, page_no: 1, revision: 1, box: [0, 0, 1, 0.5], question_id: "Q21", option_id: "A", removed: false, stale: false, transcription: null, machine_reading: null }],
    });
    const decide = vi.spyOn(api, "decide").mockResolvedValue(ws);
    const p = props(ws);
    render(<EvaluationPanel {...p} />);
    const row = screen.getByText(/t60 = 126/).closest("li")!;
    await userEvent.click(within(row).getByRole("button", { name: /✓ Award/ }));
    expect(decide).toHaveBeenCalledWith(7, expect.objectContaining({ question_id: "Q21", option_id: "A", step_id: "A1", decision: "award", expected_revision: 3 }));
  });

  it("asks for a reason before holding a step", async () => {
    const ws = workspace({
      regions: [{ id: 1, page_no: 1, revision: 1, box: [0, 0, 1, 0.5], question_id: "Q21", option_id: "A", removed: false, stale: false, transcription: null, machine_reading: null }],
    });
    const decide = vi.spyOn(api, "decide").mockResolvedValue(ws);
    render(<EvaluationPanel {...props(ws)} />);
    const row = screen.getByText(/t51 = 108/).closest("li")!;
    await userEvent.click(within(row).getByRole("button", { name: "Hold" }));
    const confirmBtn = within(row).getAllByRole("button", { name: "Hold" }).at(-1)!;
    expect(confirmBtn).toBeDisabled();
    await userEvent.type(within(row).getByPlaceholderText(/Why is this held/), "digit obscured");
    await userEvent.click(confirmBtn);
    expect(decide).toHaveBeenCalledWith(7, expect.objectContaining({ step_id: "A2", decision: "hold", reason: "digit obscured" }));
  });

  it("labels a machine reading as unconfirmed and never saves it without the teacher", async () => {
    const ws = workspace({
      regions: [{ id: 1, page_no: 1, revision: 1, box: [0, 0, 1, 0.5], question_id: "Q21", option_id: "A", removed: false, stale: false, transcription: null,
        machine_reading: { text: "t60 = 8 + 59 x 2 = 126", confidence: 0.91, model: "pp-ocrv5-server" } }],
    });
    const transcribe = vi.spyOn(api, "transcribe").mockResolvedValue(ws);
    render(<EvaluationPanel {...props(ws)} />);
    expect(screen.getByText(/Unconfirmed machine reading/)).toBeInTheDocument();
    expect(transcribe).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: /Copy into transcription/ }));
    await userEvent.click(screen.getByRole("button", { name: /Confirm transcription/ }));
    expect(transcribe).toHaveBeenCalledWith(1, "t60 = 8 + 59 x 2 = 126");
  });

  it("explains the OR rule and offers the teacher a ruling, not a maximum", () => {
    const ws = workspace({ attempted: { Q21: ["A", "B"] } });
    ws.result.questions.Q21 = { ...ws.result.questions.Q21, state: "referred" };
    render(<EvaluationPanel {...props(ws)} canAdjudicate />);
    expect(screen.getByText(/never picks the higher score/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Rule: mark option A" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Rule: mark option B" })).toBeInTheDocument();
  });

  it("saves a question remark when the teacher leaves the box", async () => {
    const ws = workspace();
    const remark = vi.spyOn(api, "remark").mockResolvedValue(ws);
    render(<EvaluationPanel {...props(ws)} />);
    await userEvent.type(screen.getByPlaceholderText(/Optional note/), "slip in line 2");
    await userEvent.tab();
    expect(remark).toHaveBeenCalledWith(7, "Q21", "slip in line 2");
  });

  it("lets the teacher accept an AI suggestion as their own step decision", async () => {
    const ws = workspace({
      machine_marks: "visible as suggestions only; they never change marks", attempted: { Q21: ["A"] },
      regions: [{ id: 1, page_no: 1, revision: 1, box: [0, 0, 1, 0.5], question_id: "Q21", option_id: "A", removed: false, stale: false, transcription: "t60 = 126", machine_reading: null }],
    });
    vi.spyOn(api, "proposals").mockResolvedValue([{ question_id: "Q21", item_id: "A1", proposal: "evidenced", proposed_ticks: 1,
      model_version: "m12", detail: { option_id: "A", line: "t60 = 126", reason: "value matches" }, timestamp: "t1" }]);
    const decide = vi.spyOn(api, "decide").mockResolvedValue(ws);
    render(<EvaluationPanel {...props(ws)} canAi />);
    expect(screen.getByRole("button", { name: "Run AI evaluation" })).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: /Accept suggestion/ }));
    expect(decide).toHaveBeenCalledWith(7, expect.objectContaining({ step_id: "A1", decision: "award", expected_revision: 3 }));
  });
});

describe("hold reason", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("stays with its own question and survives a refresh of it", async () => {
    const base = workspace();
    const [q21, q22] = base.scheme.questions;
    const scheme = { ...base.scheme, questions: [q21, q22, { ...q22, id: "Q23" }] };
    const ws = () => workspace({
      scheme, revisions: { Q21: 3, Q22: 0, Q23: 1 },
      regions: [q22.id, "Q23"].map((question_id, i) => ({ id: i + 1, page_no: 1, revision: 1, box: [0, 0, 1, 0.5] as [number, number, number, number],
        question_id, option_id: "A", removed: false, stale: false, transcription: null, machine_reading: null })),
      result: { ...base.result, questions: { ...base.result.questions, Q23: { ...base.result.questions.Q22, question_id: "Q23" } } },
    });
    const panel = (questionIndex: number) => {
      const w = ws();
      return <EvaluationPanel ws={w} question={w.scheme.questions[questionIndex]} canMark canAdjudicate={false} canRead={false} onAct={vi.fn()} onSignoff={vi.fn()} />;
    };
    const reason = () => screen.queryByPlaceholderText(/Why is this held/);
    const { rerender } = render(panel(1));
    await userEvent.click(screen.getByRole("button", { name: "Hold" }));
    await userEvent.type(reason()!, "digit obscured");
    rerender(panel(1));
    expect(reason()).toHaveValue("digit obscured");
    const w = ws();
    w.result.questions.Q22 = { ...w.result.questions.Q22, state: "referred" };
    rerender(<EvaluationPanel ws={w} question={w.scheme.questions[1]} canMark canAdjudicate={false} canRead={false} onAct={vi.fn()} onSignoff={vi.fn()} />);
    expect(reason()).not.toBeInTheDocument();          // nothing can be held while the question is referred
    rerender(panel(1));
    expect(reason()).toHaveValue("digit obscured");
    rerender(panel(2));
    expect(reason()).not.toBeInTheDocument();
  });
});
