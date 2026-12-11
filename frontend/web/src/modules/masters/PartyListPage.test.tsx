import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ApiProblem } from "@/shared/api/problem";
import { fakeApi, renderPage } from "@/test/render";

import { countries, currencies, page, walmart } from "./fixtures";
import { PARTY_KINDS } from "./format";
import { PartyListPage } from "./PartyListPage";

const buyers = PARTY_KINDS[0]!;

function render(send: (...args: unknown[]) => unknown = () => undefined) {
  const api = fakeApi(
    {
      "/api/v1/masters/parties?role=CUSTOMER&page=1": page([walmart]),
      "/api/v1/masters/countries": countries,
      "/api/v1/masters/currencies?active=true": currencies.filter((c) => c.is_active),
      "/api/v1/masters/parties/similar?name=Walmart": [
        { id: "p-wal", code: "WAL", name: "Walmart Inc.", status: "ACTIVE", reason: "SIMILAR_NAME", score: 0.82 },
      ],
    },
    send,
  );
  renderPage(<PartyListPage kind={buyers} />, { api, path: "/masters/buyers", pattern: "/masters/buyers" });
  return api;
}

describe("PartyListPage", () => {
  it("lists the buyers with their other roles and status", async () => {
    render();
    expect(await screen.findByRole("link", { name: "WAL" })).toHaveAttribute("href", "/masters/parties/p-wal");
    expect(screen.getByText("End customer")).toBeInTheDocument();
    expect(screen.getByText("Active")).toBeInTheDocument();
  });

  it("warns about duplicates while typing and asks to confirm when the server refuses", async () => {
    const duplicate = new ApiProblem({
      status: 422,
      code: "party_possible_duplicate",
      title: "This looks like a party that already exists.",
      errors: { duplicates: ["WAL — Walmart Inc. (ACTIVE)"] },
    });
    const api = render(() => {
      throw duplicate;
    });
    fireEvent.click(await screen.findByRole("button", { name: "New buyer" }));
    fireEvent.change(screen.getByLabelText(/^Code/), { target: { value: "wmt" } });
    fireEvent.change(screen.getByLabelText(/^Name/), { target: { value: "Walmart" } });
    expect(await screen.findByText("Possible duplicates")).toBeInTheDocument();
    expect(screen.getByText(/82% similar/)).toBeInTheDocument();

    fireEvent.mouseDown(screen.getByLabelText(/^Country/));
    fireEvent.click(await screen.findByRole("option", { name: "United States (US)" }));
    fireEvent.click(screen.getByRole("button", { name: "Create draft" }));
    expect(await screen.findByText("WAL — Walmart Inc. (ACTIVE)")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("I checked: this is a different company"));
    fireEvent.click(screen.getByRole("button", { name: "Create draft" }));
    await waitFor(() => expect(api.send).toHaveBeenCalledTimes(2));
    expect(api.send).toHaveBeenLastCalledWith(
      "POST",
      "/api/v1/masters/parties",
      expect.objectContaining({ code: "WMT", name: "Walmart", roles: ["CUSTOMER"], country_code: "US", confirm_not_duplicate: true }),
    );
  });
});
