import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { api, type MachineReview } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import ReviewPage from "../pages/ReviewPage";
import Login from "../pages/Login";

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); sessionStorage.clear(); });

const item = (id: number, step: string, needs: boolean, sug: "award" | "no_award") => ({
  id, question_id: "Q22", option_id: "A", step_id: step, description: `step ${step}`, max_marks: "1", suggestion: sug,
  marks: sug === "award" ? "1" : "0", confidence: needs ? 0.6 : 0.95, needs_teacher: needs, reason: "r", page_no: 1, revision: 1,
  box: [0, 0.5, 1, 0.3] as [number, number, number, number], line: "x = 2", view_sha: null, status: "open" as const, decided_by: null,
});
const review: MachineReview = {
  booklet_id: "BK-1A2B3C4D", roll_number: "", threshold: 0.9, released: true, marking_started: false, stale: false, reading: false,
  model_version: "m", machine_draft_total: "1", max_total: "2", counts: { needs_teacher: 1, confident_open: 1, decided: 0 },
  items: [item(1, "S1", false, "award"), item(2, "S2", true, "no_award")], note: "Machine suggestions are drafts.",
};

describe("teacher quick review", () => {
  it("shows only doubtful steps as cards, accepts confident ones in one click, blocks finalise until done", async () => {
    sessionStorage.setItem("karma.token", "tok");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ username: "teacher", display_name: "T", role: "teacher" }), { status: 200 })));
    vi.spyOn(api, "machineReview").mockResolvedValue(review);
    const approve = vi.spyOn(api, "approveConfident").mockResolvedValue(review);
    render(<AuthProvider><MemoryRouter initialEntries={["/booklets/5/review"]}><Routes><Route path="/booklets/:id/review" element={<ReviewPage />} /></Routes></MemoryRouter></AuthProvider>);
    expect(await screen.findByText("Needs your check (1)")).toBeInTheDocument();
    expect(screen.getByText(/machine: no award · 60%/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /Finalise & submit/ })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Accept all 1 as my decisions" }));
    expect(approve).toHaveBeenCalledWith(5, []);      // these made-up drafts have no page image
  });

  const page = () => {
    sessionStorage.setItem("karma.token", "tok");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ username: "teacher", display_name: "T", role: "teacher" }), { status: 200 })));
    return render(<AuthProvider><MemoryRouter initialEntries={["/booklets/5/review"]}><Routes><Route path="/booklets/:id/review" element={<ReviewPage />} /></Routes></MemoryRouter></AuthProvider>);
  };

  it("says a page is being read, holds “Score again” and reloads until it is done, past a failed check", async () => {
    const load = vi.spyOn(api, "machineReview")
      .mockResolvedValueOnce({ ...review, reading: true, items: [] })
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValue(review);
    page();
    expect(await screen.findByText(/Pages are being read/)).toBeInTheDocument();
    expect(screen.queryByText(/No machine scores yet/)).not.toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Score again" })).toBeDisabled();
    expect(await screen.findByText("Needs your check (1)", {}, { timeout: 6000 })).toBeInTheDocument();
    expect(screen.queryByText(/Pages are being read/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Score again" })).toBeEnabled();
    expect(load).toHaveBeenCalledTimes(3);
  }, 10_000);

  it("sends the page images the screen showed", async () => {
    const sha = "a".repeat(64);
    const shown = { ...review, items: [{ ...item(1, "S1", false, "award"), view_sha: sha }, { ...item(3, "S3", false, "award"), view_sha: sha },
      { ...item(2, "S2", true, "no_award"), view_sha: sha }] };
    vi.spyOn(api, "machineReview").mockResolvedValue(shown);
    vi.spyOn(api, "fileUrl").mockResolvedValue("blob:page");
    const approve = vi.spyOn(api, "approveConfident").mockResolvedValue(shown);
    const decide = vi.spyOn(api, "machineDecide").mockResolvedValue(shown);
    page();
    await userEvent.click(await screen.findByRole("button", { name: "Accept all 2 as my decisions" }));
    expect(approve).toHaveBeenCalledWith(5, [{ page_no: 1, revision: 1, view_sha: sha }]);
    await userEvent.click(screen.getByRole("button", { name: "✓ Award" }));
    expect(decide).toHaveBeenCalledWith(2, "award", undefined, sha);
  });
});

describe("home screen", () => {
  it("has one tab per role and pre-fills the username", async () => {
    render(<AuthProvider><Login /></AuthProvider>);
    for (const r of ["Admin", "Teacher", "Scanner"]) expect(screen.getByRole("tab", { name: r })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Scanner" }));
    expect(screen.getByLabelText("Username")).toHaveValue("scanner");
    expect(screen.getByRole("button", { name: "Sign in as Scanner" })).toBeInTheDocument();
  });
});
