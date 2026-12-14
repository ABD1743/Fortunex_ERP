import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "@/shared/api/client";
import { useAuth } from "@/shared/auth/authContext";
import { passwordSessionStore } from "@/shared/auth/passwordSession";

import { SignInGate } from "./SignInGate";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const session = (token: string) => json(200, { access_token: token, expires_at: "2099-01-01T00:00:00Z" });
const problem = (status: number, code: string, title: string) => json(status, { status, code, title });

function Inside() {
  const { getToken, onSessionEnded } = useAuth();
  const load = async () => {
    const client = createApiClient({ baseUrl: "", getCompanyId: () => undefined, getToken, onUnauthorized: onSessionEnded });
    await client.get("/api/v1/me").catch(() => undefined);
  };
  return <button onClick={() => void load()}>Inside</button>;
}

const fill = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("sign-in with employee ID and password", () => {
  const answers: Response[] = [];
  const fetchStub = vi.fn<typeof fetch>(() => Promise.resolve(answers.shift()!));
  beforeEach(() => {
    sessionStorage.clear();
    answers.length = 0;
    fetchStub.mockClear();
    vi.stubGlobal("fetch", fetchStub);
  });
  afterEach(() => {
    act(() => passwordSessionStore.set(null));
    vi.unstubAllGlobals();
  });

  it("goes from a first password to one's own, and in", async () => {
    answers.push(problem(403, "password_change_required", "Choose"), session("fxs_a"));
    render(
      <SignInGate apiBaseUrl="">
        <Inside />
      </SignInGate>,
    );
    fill(/Employee ID/, " 200101 ");
    fill(/^Password/, "abcd-efgh-jkmn-pqrs");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    const save = await screen.findByRole("button", { name: "Save and go on" });
    fill(/^New password \*|^New password$/, "green river under the bridge");
    fill(/New password again/, "something else");
    expect(save).toBeDisabled();
    fill(/New password again/, "green river under the bridge");
    fireEvent.click(save);

    expect(await screen.findByText("Inside")).toBeInTheDocument();
    const [url, init] = fetchStub.mock.calls[1] as [string, RequestInit];
    expect(url).toBe("/api/v1/auth/change-password");
    expect(JSON.parse(init.body as string)).toEqual({
      login: "200101",
      password: "abcd-efgh-jkmn-pqrs",
      new_password: "green river under the bridge",
    });
    expect(JSON.stringify({ ...sessionStorage })).not.toContain("green river");
  });

  it("shows why it was refused and empties the password", async () => {
    answers.push(problem(401, "sign_in_refused", "The ID or the password is wrong."));
    render(<SignInGate apiBaseUrl="">x</SignInGate>);
    fill(/Employee ID/, "200101");
    fill(/^Password/, "wrong");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("The ID or the password is wrong.")).toBeInTheDocument();
    expect(screen.getByLabelText(/^Password/)).toHaveValue("");
  });

  it("comes back to the sign-in page when the session has ended", async () => {
    passwordSessionStore.set({ token: "fxs_a", expiresAt: Date.now() + 60_000, login: "200101" });
    answers.push(problem(401, "session_ended", "Your session has ended."));
    render(
      <SignInGate apiBaseUrl="">
        <Inside />
      </SignInGate>,
    );
    fireEvent.click(screen.getByText("Inside"));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument());
  });

  it("offers Microsoft only where it is set up", () => {
    const { rerender } = render(<SignInGate apiBaseUrl="">x</SignInGate>);
    expect(screen.queryByRole("button", { name: "Sign in with Microsoft" })).not.toBeInTheDocument();
    rerender(
      <SignInGate apiBaseUrl="" microsoft={{ signedIn: false, wrap: () => <p>Microsoft</p> }}>
        x
      </SignInGate>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Sign in with Microsoft" }));
    expect(screen.getByText("Microsoft")).toBeInTheDocument();
  });
});
