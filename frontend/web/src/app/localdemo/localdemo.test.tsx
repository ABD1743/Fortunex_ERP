import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useAuth } from "@/shared/auth/authContext";

import { LocalDemoSignIn } from "./LocalDemoSignIn";
import { tokenSource } from "./session";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("local demo token source", () => {
  it("keeps one token and asks again shortly before it expires", async () => {
    let seconds = 1_000;
    let issued = 0;
    const fetchImpl = vi.fn(async () => json({ access_token: `t${++issued}`, expires_at: seconds + 600 }));
    const token = tokenSource("a@demo", fetchImpl as unknown as typeof fetch, () => seconds * 1000);
    expect([await token(), await token()]).toEqual(["t1", "t1"]);
    seconds += 560;
    expect(await token()).toBe("t2");
    expect(fetchImpl).toHaveBeenCalledWith("/localdemo/token", expect.objectContaining({ body: '{"email":"a@demo"}' }));
  });

  it("recovers after the server was not ready", async () => {
    const answers = [json({}, 503), json({ access_token: "ok", expires_at: 9_999_999_999 })];
    const token = tokenSource("a@demo", (async () => answers.shift()!) as typeof fetch);
    await expect(token()).rejects.toThrow("503");
    expect(await token()).toBe("ok");
  });
});

describe("LocalDemoSignIn", () => {
  beforeEach(() => sessionStorage.clear());
  afterEach(() => vi.unstubAllGlobals());

  function Inside() {
    const { getToken } = useAuth();
    return <button onClick={() => void getToken()}>Inside</button>;
  }

  it("shows the application only after a person is chosen", async () => {
    const person = { email: "merchandiser@demo", name: "Demo Merchandiser", job_title: "Merchandiser" };
    const fetchStub = vi.fn(async (url: string) =>
      url === "/localdemo/people" ? json({ people: [person] }) : json({ access_token: "t", expires_at: 9_999_999_999 }),
    );
    vi.stubGlobal("fetch", fetchStub);
    render(
      <LocalDemoSignIn>
        <Inside />
      </LocalDemoSignIn>,
    );
    expect(screen.queryByText("Inside")).not.toBeInTheDocument();
    fireEvent.click(await screen.findByText("Demo Merchandiser"));
    fireEvent.click(await screen.findByText("Inside"));
    await waitFor(() => expect(fetchStub).toHaveBeenCalledWith("/localdemo/token", expect.anything()));
  });
});
