import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, renderPage } from "@/test/render";

import { ApprovalsPage } from "./ApprovalsPage";
import { inboxItem, summary } from "./fixtures";

const page = <T,>(results: T[]) => ({ count: results.length, next: null, previous: null, results });

describe("ApprovalsPage", () => {
  it("lists what waits for me with its deadline state", async () => {
    const api = fakeApi({ "/api/v1/approvals/inbox?page=1": page([inboxItem]) });
    renderPage(<ApprovalsPage />, { api, path: "/approvals" });

    expect(await screen.findByRole("link", { name: "CST-0001" })).toHaveAttribute("href", "/approvals/req-1");
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getByText("Asha Merchant")).toBeInTheDocument();
  });

  it("says so when nothing is waiting", async () => {
    const api = fakeApi({ "/api/v1/approvals/inbox?page=1": page([]) });
    renderPage(<ApprovalsPage />, { api, path: "/approvals" });
    expect(await screen.findByText("Nothing is waiting for your approval.")).toBeInTheDocument();
  });

  it("shows my submitted requests on their own tab", async () => {
    const api = fakeApi({
      "/api/v1/approvals/inbox?page=1": page([]),
      "/api/v1/approvals/requests?box=submitted&page=1": page([summary]),
    });
    renderPage(<ApprovalsPage />, { api, path: "/approvals" });
    fireEvent.click(await screen.findByRole("tab", { name: "Submitted by me" }));

    expect(await screen.findByText("BH / MM approval")).toBeInTheDocument();
    expect(api.get).toHaveBeenCalledWith("/api/v1/approvals/requests?box=submitted&page=1", expect.anything());
  });
});
