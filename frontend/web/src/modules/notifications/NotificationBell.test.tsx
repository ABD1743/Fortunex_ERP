import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, renderPage } from "@/test/render";

import { page, read, unread } from "./fixtures";
import { NotificationBell } from "./NotificationBell";

const routes = {
  "/api/v1/notifications/summary": { unread: 1 },
  "/api/v1/notifications/?page_size=10": page([unread, read]),
};

describe("NotificationBell", () => {
  it("shows the unread count and opens the latest notifications", async () => {
    renderPage(<NotificationBell />, { api: fakeApi(routes) });

    const bell = await screen.findByRole("button", { name: "Notifications, 1 unread" });
    fireEvent.click(bell);
    expect(await screen.findByRole("button", { name: `Unread: ${unread.title}` })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: read.title })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See all notifications" })).toHaveAttribute("href", "/notifications");
  });

  it("marks a notification read and opens its record", async () => {
    const api = fakeApi(routes, () => ({ ...unread, is_read: true }));
    renderPage(<NotificationBell />, { api, otherRoutes: { "/approvals/:id": <p>Approval record</p> } });

    fireEvent.click(await screen.findByRole("button", { name: "Notifications, 1 unread" }));
    fireEvent.click(await screen.findByRole("button", { name: `Unread: ${unread.title}` }));

    await waitFor(() => expect(api.send).toHaveBeenCalledWith("POST", "/api/v1/notifications/n-1/read"));
    expect(await screen.findByText("Approval record")).toBeInTheDocument();
  });

  it("marks everything read", async () => {
    const api = fakeApi(routes, () => ({ updated: 1 }));
    renderPage(<NotificationBell />, { api });

    fireEvent.click(await screen.findByRole("button", { name: "Notifications, 1 unread" }));
    fireEvent.click(await screen.findByRole("button", { name: "Mark all as read" }));
    await waitFor(() => expect(api.send).toHaveBeenCalledWith("POST", "/api/v1/notifications/read-all", {}));
  });
});
