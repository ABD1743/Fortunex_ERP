import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { page } from "@/modules/documents/fixtures";
import { fakeApi, renderPage } from "@/test/render";

import { AutomationSettingsPage } from "./AutomationSettingsPage";
import { DocumentInboxPage } from "./DocumentInboxPage";
import { DraftReviewPage } from "./DraftReviewPage";
import { aiStatus, draft, draftSummary, policy, rules, run, text } from "./fixtures";
import type { DraftDetail } from "./types";

const DRAFT = "/api/v1/ai/drafts/draft-1";

describe("DraftReviewPage for a reader", () => {
  it("shows the draft without any way to change it", async () => {
    renderDraft({ ...draft, can_review: false });
    expect(await screen.findByText(/You can read this draft/)).toBeInTheDocument();
    expect(screen.getByText(/Team Rani/)).toBeInTheDocument();
    for (const name of ["Send for approval", "Reject", "Check again", "Add line"])
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
  });
});

function renderDraft(value: DraftDetail, send?: (...args: unknown[]) => unknown) {
  const api = fakeApi({ [DRAFT]: value, "/api/v1/documents/versions/ver-1/text": text }, send);
  renderPage(<DraftReviewPage />, { api, path: "/ai/drafts/draft-1", pattern: "/ai/drafts/:draftId" });
  return api;
}

describe("DocumentInboxPage", () => {
  it("lists drafts to review and says no model is connected", async () => {
    const api = fakeApi({
      "/api/v1/ai/status": aiStatus,
      "/api/v1/ai/drafts?page=1&status=READY_FOR_REVIEW": page([draftSummary]),
    });
    renderPage(<DocumentInboxPage />, { api, path: "/ai/inbox" });
    const table = await screen.findByRole("table", { name: "Drafts" });
    expect(within(table).getByRole("link", { name: "PO-77" })).toHaveAttribute("href", "/ai/drafts/draft-1");
    expect(within(table).getByText("USD 1,650.00")).toBeInTheDocument();
    expect(await screen.findByText(/No AI model is connected/)).toBeInTheDocument();
  });

  it("shows why a document was not read and reads it again", async () => {
    const api = fakeApi({ "/api/v1/ai/status": aiStatus, "/api/v1/ai/runs?page=1": page([run]) }, () => run);
    renderPage(<DocumentInboxPage />, { api, path: "/ai/inbox?view=runs" });
    expect(await screen.findByText(/No fixed reader knows this layout/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Read orders.csv again" }));
    await waitFor(() => expect(api.send).toHaveBeenCalledWith("POST", "/api/v1/ai/versions/ver-1/extract"));
  });
});

describe("DraftReviewPage", () => {
  it("shows fields beside the document and sends a clean draft for approval", async () => {
    const pending: DraftDetail = {
      ...draft,
      status: "PENDING_APPROVAL",
      row_version: 4,
      approval_request_id: "req-1",
      submitted_by: { id: "u1", name: "Test Merchant" },
      submitted_at: "2026-12-11T09:00:00Z",
    };
    const api = renderDraft(draft, () => pending);
    expect(await screen.findByLabelText("PO number")).toHaveValue("PO-77");
    expect(await screen.findByRole("table", { name: "Sheet orders" })).toBeInTheDocument();
    expect(screen.getByText(/FALA · Falabella \(100%\)/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Send for approval" }));
    expect(await screen.findByRole("link", { name: "Open the approval request" })).toHaveAttribute(
      "href",
      "/approvals/req-1",
    );
    expect(api.send).toHaveBeenCalledWith("POST", `${DRAFT}/submit`, { row_version: 3 });
    expect(screen.queryByLabelText("PO number")).not.toBeInTheDocument(); // read-only now
  });

  it("lets a person confirm a value the document does not show", async () => {
    const message = "Unit price 9.99 is not in the document.";
    const blocked: DraftDetail = {
      ...draft,
      blocking: true,
      rule_results: [
        { code: "ORD-NOT-IN-DOCUMENT", outcome: "ERROR", message, paths: ["lines.L001.unit_price"], description: "" },
        { code: "ORD-LINE-AMOUNT", outcome: "ERROR", message: "Amount differs.", paths: ["lines.L001"], description: "" },
      ],
    };
    const fields = draft.fields.map((f) =>
      f.path === "po_number" ? { ...f, corrected: true, corrected_by: { id: "u1", name: "Test Merchant" } } : f,
    );
    const api = renderDraft(blocked, () => ({ ...draft, fields, row_version: 4 }));
    const confirm = await screen.findByRole("button", { name: `Confirm: ${message}` });
    expect(screen.getAllByText("Confirm value")).toHaveLength(1); // a wrong amount cannot be waved through
    fireEvent.click(confirm);
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("PATCH", DRAFT, {
        row_version: 3,
        changes: [{ op: "confirm", path: "lines.L001.unit_price" }],
      }),
    );
    expect(await screen.findByText("Confirmed by Test Merchant")).toBeInTheDocument();
  });

  it("checks a blocked draft again, e.g. once its buyer exists", async () => {
    const api = renderDraft({ ...draft, blocking: true }, () => ({ ...draft, row_version: 4 }));
    expect(await screen.findByRole("button", { name: "Send for approval" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await waitFor(() => expect(api.send).toHaveBeenCalledWith("POST", `${DRAFT}/recheck`, { row_version: 3 }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Send for approval" })).toBeEnabled());
  });

  it("saves corrections before the draft can be sent", async () => {
    const api = renderDraft(draft, () => ({ ...draft, row_version: 4 }));
    fireEvent.change(await screen.findByLabelText("Size M, line L001"), { target: { value: "250" } });
    fireEvent.click(screen.getByRole("button", { name: "Remove line L002" }));
    expect(screen.queryByRole("button", { name: "Send for approval" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save corrections (2)" }));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("PATCH", DRAFT, {
        row_version: 3,
        changes: [
          { op: "replace", path: "lines.L001.sizes.M", value: 250 },
          { op: "remove_line", path: "lines.L002" },
        ],
      }),
    );
    expect(await screen.findByRole("button", { name: "Send for approval" })).toBeEnabled();
  });

  it("keeps a draft with errors, or without a save target, out of approval", async () => {
    const message = "Ship date is before the PO date.";
    renderDraft({
      ...draft,
      blocking: true,
      target: null,
      rule_results: [{ code: "ORD-DATE-ORDER", outcome: "ERROR", message, paths: ["ship_date"], description: "" }],
    });
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(screen.getByText(/No ERP module saves Sales Order Excel drafts yet/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send for approval" })).toBeDisabled();
  });

  it("needs a reason to reject", async () => {
    const api = renderDraft(draft, () => ({ ...draft, status: "REJECTED", status_reason: "Duplicate", row_version: 4 }));
    fireEvent.click(await screen.findByRole("button", { name: "Reject" }));
    const confirm = await screen.findByRole("button", { name: "Reject draft" });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Duplicate" } });
    fireEvent.click(confirm);
    expect(await screen.findByText("Rejected: Duplicate")).toBeInTheDocument();
    expect(api.send).toHaveBeenCalledWith("POST", `${DRAFT}/reject`, { row_version: 3, reason: "Duplicate" });
  });
});

describe("AutomationSettingsPage", () => {
  it("switches AI off, changes thresholds and keeps locked rules on", async () => {
    const setting = { ai_enabled: true, monthly_budget_usd: null, row_version: 1, updated_at: null };
    const api = fakeApi(
      {
        "/api/v1/ai/status": aiStatus,
        "/api/v1/ai/settings": setting,
        "/api/v1/ai/policies": [policy],
        "/api/v1/rules/": rules,
      },
      (_, path) => (path === "/api/v1/ai/settings" ? { ...setting, ai_enabled: false, row_version: 2 } : policy),
    );
    renderPage(<AutomationSettingsPage />, { api, path: "/ai/settings" });

    fireEvent.click(await screen.findByLabelText("Read documents automatically"));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("PUT", "/api/v1/ai/settings", {
        row_version: 1,
        ai_enabled: false,
        monthly_budget_usd: null,
      }),
    );

    fireEvent.change(await screen.findByLabelText("Buyer PO high from"), { target: { value: "95" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Buyer PO" }));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("PUT", "/api/v1/ai/policies/BUYER_PO", {
        level: "L2",
        green_threshold: 95,
        amber_threshold: 60,
        note: "",
      }),
    );
    expect(await screen.findByLabelText("ORD-READER-CHECKS on")).toBeDisabled();
  });
});
