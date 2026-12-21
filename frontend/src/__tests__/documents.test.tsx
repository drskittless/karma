import { describe, expect, it } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { DocStatus, sourceLabel } from "../components/Documents";
import Marksheet from "../components/Marksheet";
import { demoMode, useDemoMode } from "../lib/mode";
import type { Doc } from "../lib/api";
import { report } from "./fixtures";

const doc = (over: Partial<Doc> = {}): Doc => ({
  doc_id: "a".repeat(32), kind: "answer_booklet", exam_id: 1, booklet_pk: 1, sha256: "b".repeat(64), filename: "x.pdf",
  size: 1000, pages: 45, status: "processing", pages_done: 3, message: "", superseded: false, uploaded_by: "scanner",
  created_at: null, processed_at: null, ...over,
});

describe("document status", () => {
  it("shows the server's real page counter, never an estimate", () => {
    render(<DocStatus doc={doc()} />);
    expect(screen.getByText("processing 3/45 pages")).toBeInTheDocument();
  });
  it("reports a missing upload and failures plainly", () => {
    render(<><DocStatus doc={null} /><DocStatus doc={doc({ status: "failed", message: "cannot open" })} /></>);
    expect(screen.getByText("not uploaded")).toBeInTheDocument();
    expect(screen.getByText("failed")).toBeInTheDocument();
  });
  it("labels machine readings as unconfirmed and missing readings as manual", () => {
    expect(sourceLabel("model:pp-ocrv5-server")).toMatch(/unconfirmed/);
    expect(sourceLabel("none")).toMatch(/transcribe manually/);
    expect(sourceLabel("pdf_text")).toBe("PDF text layer");
  });
});

describe("demo mode", () => {
  it("is off by default and toggles for the tab", () => {
    function Probe() { const [on] = useDemoMode(); return <span>{on ? "demo" : "operational"}</span>; }
    render(<Probe />);
    expect(screen.getByText("operational")).toBeInTheDocument();
    act(() => demoMode.set(true));
    expect(screen.getByText("demo")).toBeInTheDocument();
    act(() => demoMode.set(false));
  });
});

describe("marksheet justification", () => {
  it("shows each step's justification and the cited documents", () => {
    const r = structuredClone(report);
    r.questions[0].steps[0].justification = "Awarded by teacher — meets scheme step: t60 = 126 (evidence: page 1 rev 1)";
    r.documents = { answer_booklet: { doc_id: "d".repeat(32), sha256: "e".repeat(64), filename: "b.pdf", pages: 4 }, question_paper: null, answer_key: null };
    render(<Marksheet report={r} />);
    expect(screen.getByText(/meets scheme step: t60 = 126/)).toBeInTheDocument();
    expect(screen.getByText(/answer booklet dddddddddddd/)).toBeInTheDocument();
  });
});

describe("machine suggestions panel", () => {
  it("stays off unless the exam enables AI suggestions and never calls the server", async () => {
    const { vi } = await import("vitest");
    const { api } = await import("../lib/api");
    const { workspace, scheme } = await import("./fixtures");
    const MachineSuggestions = (await import("../components/MachineSuggestions")).default;
    const spy = vi.spyOn(api, "proposals");
    render(<MachineSuggestions ws={workspace()} question={scheme.questions[0]} />);
    expect(screen.getByText(/not enabled for this examination/)).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
    spy.mockRestore();
  });
  it("shows suggestions as a second opinion when the exam enables them", async () => {
    const { vi } = await import("vitest");
    const { api } = await import("../lib/api");
    const { workspace, scheme } = await import("./fixtures");
    const MachineSuggestions = (await import("../components/MachineSuggestions")).default;
    const spy = vi.spyOn(api, "proposals").mockResolvedValue([
      { question_id: "Q21", item_id: "A1", proposal: "evidenced", proposed_ticks: 1, model_version: "m12-maths-parser-1",
        detail: { option_id: "A", line: "t60 = 126", reason: "value matches" }, timestamp: "t1" },
      { question_id: "Q21", item_id: "A2", proposal: "refer", proposed_ticks: 0, model_version: "m12-maths-parser-1",
        detail: { option_id: "A", line: "", reason: "no automatic check in the signed scheme" }, timestamp: "t2" },
    ]);
    render(<MachineSuggestions ws={workspace({ machine_marks: "visible as suggestions only" })} question={scheme.questions[0]} />);
    expect(await screen.findByText("suggests award")).toBeInTheDocument();
    expect(screen.getByText(/Your decision is the mark/)).toBeInTheDocument();
    expect(screen.getByText("no suggestion — teacher decides")).toBeInTheDocument();
    spy.mockRestore();
  });
});
