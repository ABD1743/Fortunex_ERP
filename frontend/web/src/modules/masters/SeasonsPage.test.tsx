import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, renderPage } from "@/test/render";

import { page, season } from "./fixtures";
import { SeasonsPage } from "./SeasonsPage";

describe("SeasonsPage", () => {
  it("lists buyer calendars and creates a season", async () => {
    const api = fakeApi(
      {
        "/api/v1/masters/seasons?page=1": page([season]),
        "/api/v1/masters/parties?role=CUSTOMER&status=ACTIVE&page=1": page([]),
      },
      () => season,
    );
    renderPage(<SeasonsPage />, { api });
    expect(await screen.findByText("C3A-25")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "CAT" })).toHaveAttribute("href", "/masters/parties/p-cat");

    fireEvent.click(screen.getByRole("button", { name: "New season" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/^Code/), { target: { value: "s1-26" } });
    fireEvent.change(within(dialog).getByLabelText(/^Name/), { target: { value: "Spring 1 2026" } });
    fireEvent.change(within(dialog).getByLabelText("Year"), { target: { value: "2026" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith(
        "POST",
        "/api/v1/masters/seasons",
        expect.objectContaining({ code: "S1-26", name: "Spring 1 2026", year: 2026, buyer_id: null }),
      ),
    );
  });
});
