import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, renderPage } from "@/test/render";

import { countries, factory } from "./fixtures";
import { PartyDetailPage } from "./PartyDetailPage";
import type { PartyDetail } from "./types";

function render(party: PartyDetail = factory, send: (...args: unknown[]) => unknown = () => party) {
  const api = fakeApi({ "/api/v1/masters/parties/p-ssl": party, "/api/v1/masters/countries": countries }, send);
  renderPage(<PartyDetailPage />, { api, path: "/masters/parties/p-ssl", pattern: "/masters/parties/:partyId" });
  return api;
}

describe("PartyDetailPage", () => {
  it("shows the factory record with profile, expired certificate and AI origin", async () => {
    render();
    expect(await screen.findByRole("heading", { name: "SSL · Square Sweaters Ltd" })).toBeInTheDocument();
    expect(screen.getByText("AI draft")).toBeInTheDocument();
    expect(screen.getByText("250,000")).toBeInTheDocument();
    expect(screen.getByText("Sweater")).toBeInTheDocument();
    expect(screen.getByText("Expired")).toBeInTheDocument();
    expect(screen.getByText("BIN 000111222")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Factories" })).toHaveAttribute("href", "/masters/factories");
  });

  it("submits a draft for approval", async () => {
    const api = render(factory, () => ({ ...factory, status: "PENDING_APPROVAL", row_version: 4 }));
    fireEvent.click(await screen.findByRole("button", { name: "Submit for approval" }));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("POST", "/api/v1/masters/parties/p-ssl/submit", { row_version: 3 }),
    );
    expect(await screen.findByText(/Waiting for approval by the Commercial Head/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change" })).not.toBeInTheDocument();
  });

  it("needs a reason to put an active party on hold", async () => {
    const active = { ...factory, status: "ACTIVE" as const };
    const api = render(active);
    fireEvent.click(await screen.findByRole("button", { name: "Put on hold" }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Put on hold" });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText(/Reason/), { target: { value: "Audit failed" } });
    fireEvent.click(confirm);
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("POST", "/api/v1/masters/parties/p-ssl/status", {
        row_version: 3,
        status: "ON_HOLD",
        reason: "Audit failed",
      }),
    );
  });

  it("adds a contact who receives documents", async () => {
    const api = render(factory, () => ({ id: "ct-1" }));
    fireEvent.click(await screen.findByRole("button", { name: "Add contact" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/^Name/), { target: { value: "Rahim" } });
    fireEvent.change(within(dialog).getByLabelText("E-mail"), { target: { value: "rahim@example.com" } });
    fireEvent.click(within(dialog).getByLabelText("Receives shipping and commercial documents"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith(
        "POST",
        "/api/v1/masters/parties/p-ssl/contacts",
        expect.objectContaining({ name: "Rahim", email: "rahim@example.com", receives_documents: true }),
      ),
    );
  });
});
