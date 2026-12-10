import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, renderPage } from "@/test/render";

import { page, read, unread } from "./fixtures";
import { NotificationsPage } from "./NotificationsPage";

describe("NotificationsPage", () => {
  it("lists unread first and everything on the All tab", async () => {
    const api = fakeApi({
      "/api/v1/notifications/?page=1&unread=true": page([unread]),
      "/api/v1/notifications/?page=1": page([unread, read]),
    });
    renderPage(<NotificationsPage />, { api, path: "/notifications" });

    expect(await screen.findByRole("button", { name: `Unread: ${unread.title}` })).toBeInTheDocument();
    expect(screen.queryByText(read.title)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "All" }));
    expect(await screen.findByText(read.title)).toBeInTheDocument();
  });

  it("says when everything is read", async () => {
    const api = fakeApi({ "/api/v1/notifications/?page=1&unread=true": page([]) });
    renderPage(<NotificationsPage />, { api, path: "/notifications" });
    expect(await screen.findByText("You are all caught up.")).toBeInTheDocument();
  });
});
