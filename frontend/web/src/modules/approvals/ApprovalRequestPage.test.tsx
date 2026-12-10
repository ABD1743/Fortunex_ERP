import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ApiProblem } from "@/shared/api/problem";
import { fakeApi, renderPage } from "@/test/render";

import { ApprovalRequestPage } from "./ApprovalRequestPage";
import { detail } from "./fixtures";

const route = { path: "/approvals/req-1", pattern: "/approvals/:requestId" };

describe("ApprovalRequestPage", () => {
  it("shows steps, history and only the commands the user may use", async () => {
    const api = fakeApi({ "/api/v1/approvals/requests/req-1": detail });
    renderPage(<ApprovalRequestPage />, { api, ...route });

    expect(await screen.findByRole("heading", { name: "CST-0001" })).toBeInTheDocument();
    expect(screen.getByText("Management approval")).toBeInTheDocument();
    expect(screen.getByText(/Approver: Business Head/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "History" })).toBeInTheDocument();
    expect(screen.getAllByText("Submitted")).toHaveLength(2); // header field and timeline entry
    const toolbar = screen.getByRole("toolbar", { name: "Approval commands" });
    expect(toolbar).toHaveTextContent("Approve");
    expect(toolbar).not.toHaveTextContent("Withdraw");
  });

  it("approves with the version that was on screen", async () => {
    const approved = { ...detail, current_step_no: 2, available_actions: [], row_version: 4 };
    const api = fakeApi({ "/api/v1/approvals/requests/req-1": detail }, () => approved);
    renderPage(<ApprovalRequestPage />, { api, ...route });

    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    fireEvent.change(screen.getByLabelText(/Remark/), { target: { value: "Margin fine" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Approve" }).at(-1)!);

    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("POST", "/api/v1/approvals/requests/req-1/approve", {
        row_version: 3,
        comment: "Margin fine",
      }),
    );
  });

  it("tells the user when someone else acted first", async () => {
    const api = fakeApi({ "/api/v1/approvals/requests/req-1": detail }, () => {
      throw new ApiProblem({ status: 409, code: "concurrency_conflict", title: "Changed" });
    });
    renderPage(<ApprovalRequestPage />, { api, ...route });

    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Approve" }).at(-1)!);
    expect(await screen.findByText(/Someone acted on this request/)).toBeInTheDocument();
  });
});
