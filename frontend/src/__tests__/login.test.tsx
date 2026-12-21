import { describe, expect, it, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthProvider, useAuth } from "../lib/auth";
import Login from "../pages/Login";

function Shell() {
  const { user } = useAuth();
  return user ? <p>Signed in as {user.role}</p> : <Login />;
}

afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); });

describe("Login", () => {
  it("signs in and keeps the token for the tab only", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ token: "tok", user: { username: "teacher", display_name: "Teacher", role: "teacher" } }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    render(<AuthProvider><Shell /></AuthProvider>);
    await userEvent.clear(screen.getByLabelText("Username")); await userEvent.type(screen.getByLabelText("Username"), "teacher");
    await userEvent.type(screen.getByLabelText("Password"), "secret-password");
    await userEvent.click(screen.getByRole("button", { name: /Sign in/ }));
    expect(await screen.findByText("Signed in as teacher")).toBeInTheDocument();
    expect(sessionStorage.getItem("karma.token")).toBe("tok");
    expect(fetchMock).toHaveBeenCalledWith("/api/auth/login", expect.objectContaining({ method: "POST" }));
  });

  it("shows the server's error on a wrong password", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "wrong username or password" }), { status: 401 })));
    render(<AuthProvider><Shell /></AuthProvider>);
    await userEvent.clear(screen.getByLabelText("Username")); await userEvent.type(screen.getByLabelText("Username"), "x");
    await userEvent.type(screen.getByLabelText("Password"), "y");
    await userEvent.click(screen.getByRole("button", { name: /Sign in/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("wrong username or password");
  });
});
