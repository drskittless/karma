import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider, can } from "../lib/auth";
import Layout from "../components/Layout";

afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); });

async function navFor(role: string) {
  sessionStorage.setItem("karma.token", "tok");
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ username: role, display_name: role, role }), { status: 200 })));
  render(<AuthProvider><MemoryRouter><Layout /></MemoryRouter></AuthProvider>);
  await screen.findByText(new RegExp(`^${role}`, "i"), { selector: "div" });
  return screen.getByRole("navigation", { name: "Main" }).textContent ?? "";
}

describe("three-role navigation (no Gate 4)", () => {
  it("admin sees setup, users, results, audit and settings", async () => {
    const nav = await navFor("admin");
    for (const item of ["Dashboard", "Results & statistics", "Users & assignments", "Audit log", "Settings"]) expect(nav).toContain(item);
    expect(nav).not.toMatch(/Gate 4/);
  });
  it("teacher sees results and rescan requests but not users, audit or settings", async () => {
    const nav = await navFor("teacher");
    expect(nav).toContain("Rescan requests");
    expect(nav).toContain("Results & statistics");
    expect(nav).toContain("Try one question");
    for (const item of ["Users", "Audit log", "Settings", "Gate 4"]) expect(nav).not.toContain(item);
  });
  it("scanner sees only the dashboard and rescan requests", async () => {
    const nav = await navFor("scanner");
    expect(nav).toBe("DashboardRescan requests");
  });
  it("permission mirror matches the server matrix", () => {
    const u = (role: "admin" | "teacher" | "scanner") => ({ username: role, display_name: role, role });
    expect(can(u("admin"), "mark")).toBe(false);
    expect(can(u("admin"), "publish_results")).toBe(true);
    expect(can(u("teacher"), "upload_reference")).toBe(false);
    expect(can(u("teacher"), "sign_off")).toBe(true);
    expect(can(u("teacher"), "rescan")).toBe(false);
    expect(can(u("scanner"), "view_answer_key")).toBe(false);
    expect(can(u("scanner"), "rescan")).toBe(true);
  });
});
