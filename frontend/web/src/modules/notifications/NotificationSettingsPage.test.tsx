import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, renderPage } from "@/test/render";

import { preferences } from "./fixtures";
import { NotificationSettingsPage } from "./NotificationSettingsPage";

describe("NotificationSettingsPage", () => {
  it("turns e-mail off for one type and keeps mandatory ones locked", async () => {
    const api = fakeApi({ "/api/v1/notifications/preferences": preferences }, () => [
      { ...preferences[0], email: false },
      preferences[1],
    ]);
    renderPage(<NotificationSettingsPage />, { api, path: "/settings/notifications" });

    const escalated = await screen.findByRole("switch", { name: "Approval escalated to me by e-mail (required)" });
    expect(escalated).toBeDisabled();
    expect(escalated).toBeChecked();

    const waiting = screen.getByRole("switch", { name: "Approval waiting for me by e-mail" });
    fireEvent.click(waiting);
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("PUT", "/api/v1/notifications/preferences", {
        preferences: [{ type_code: "approvals.step_waiting", email: false }],
      }),
    );
    await waitFor(() => expect(screen.getByRole("switch", { name: "Approval waiting for me by e-mail" })).not.toBeChecked());
  });
});
