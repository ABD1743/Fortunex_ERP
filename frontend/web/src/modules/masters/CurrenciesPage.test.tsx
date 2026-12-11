import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, renderPage } from "@/test/render";

import { CurrenciesPage } from "./CurrenciesPage";
import { currencies, page } from "./fixtures";

function render() {
  const api = fakeApi(
    {
      "/api/v1/masters/currencies": currencies,
      "/api/v1/masters/currencies?active=true": currencies.filter((c) => c.is_active),
      "/api/v1/masters/exchange-rates?page=1": page([
        {
          id: "r-1",
          from_currency: "USD",
          to_currency: "BDT",
          rate_date: "2026-12-01",
          rate_type: "SPOT",
          rate: "121.50000000",
          source: "Bangladesh Bank",
          created_at: "2026-12-01T08:00:00Z",
        },
      ]),
    },
    () => ({}),
  );
  renderPage(<CurrenciesPage />, { api });
  return api;
}

describe("CurrenciesPage", () => {
  it("switches a currency on", async () => {
    const api = render();
    fireEvent.click(await screen.findByLabelText("JPY in use"));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("PATCH", "/api/v1/masters/currencies/JPY", { row_version: 1, is_active: true }),
    );
  });

  it("shows and adds exchange rates", async () => {
    const api = render();
    fireEvent.click(await screen.findByRole("tab", { name: "Exchange rates" }));
    expect(await screen.findByText("121.5")).toBeInTheDocument();
    expect(screen.getByText("Bangladesh Bank")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "New rate" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/^Rate/), { target: { value: "122.25" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith(
        "POST",
        "/api/v1/masters/exchange-rates",
        expect.objectContaining({ from_currency: "USD", to_currency: "BDT", rate: "122.25", rate_type: "SPOT" }),
      ),
    );
  });
});
