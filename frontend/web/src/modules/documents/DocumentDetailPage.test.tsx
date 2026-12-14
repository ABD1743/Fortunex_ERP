import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Me } from "@/shared/api/types";
import { fakeApi, renderPage } from "@/test/render";

import { DocumentDetailPage } from "./DocumentDetailPage";
import { detail, needsReview, types } from "./fixtures";

const rani = { id: "team-rani", code: "RANI", name: "Team Rani" };
const text = { pages: [{ no: 1, method: "TEXT", text: "PURCHASE ORDER 4501234567" }], sheets: [], notes: [], truncated: false };

function render(document = detail, send: (...args: unknown[]) => unknown = () => undefined, as: Partial<Me> = {}) {
  const api = fakeApi(
    {
      "/api/v1/documents/types": types,
      "/api/v1/access/teams?for=documents.upload,documents.manage": [rani, { id: "team-amit", code: "AMIT", name: "Team Amit" }],
      "/api/v1/documents/doc-1": document,
      "/api/v1/documents/versions/ver-1/text": text,
    },
    send,
  );
  renderPage(<DocumentDetailPage />, { api, path: "/documents/doc-1", pattern: "/documents/:documentId", as });
  return api;
}

describe("DocumentDetailPage", () => {
  it("shows the document, its content and why it was typed", async () => {
    render();
    expect(await screen.findByRole("heading", { name: "PO 4501234567" })).toBeInTheDocument();
    expect(await screen.findByText("PURCHASE ORDER 4501234567")).toBeInTheDocument();
    expect(screen.getByText(/Recognised automatically \(90%\)/)).toBeInTheDocument();
    expect(screen.getByText(/Purchase order title/)).toBeInTheDocument();
  });

  it("confirms the type of a document that needs review", async () => {
    const api = render(needsReview, () => detail);
    expect(await screen.findByText(/could not be recognised with confidence/)).toBeInTheDocument();
    fireEvent.mouseDown(screen.getByLabelText("Document type"));
    fireEvent.click(await screen.findByRole("option", { name: "Tech pack" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("PATCH", "/api/v1/documents/doc-1", { row_version: 2, doc_type: "TECH_PACK" }),
    );
  });

  it("downloads through a signed link", async () => {
    const api = render(detail, () => ({ url: "/api/v1/documents/files/tok", expires_at: "2026-12-01T08:05:00Z" }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    fireEvent.click(await screen.findByRole("button", { name: "Download" }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(api.send).toHaveBeenCalledWith("POST", "/api/v1/documents/versions/ver-1/download-link");
    click.mockRestore();
  });

  it("gives the document to another team", async () => {
    const api = render(detail, () => detail, { teams: [] }); // works for every team
    await screen.findByRole("heading", { name: "PO 4501234567" });
    fireEvent.mouseDown(screen.getByLabelText("Team"));
    fireEvent.click(await screen.findByRole("option", { name: "Team Amit" }));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("PATCH", "/api/v1/documents/doc-1", {
        row_version: 2,
        business_team_id: "team-amit",
      }),
    );
  });

  it("offers a Business Head only to take a document without a team", async () => {
    const api = render({ ...detail, business_team: null, allowed_actions: ["set_team"] }, () => detail);
    expect(await screen.findByLabelText("Title")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Archive" })).not.toBeInTheDocument();
    fireEvent.mouseDown(screen.getByLabelText("Team"));
    fireEvent.click(await screen.findByRole("option", { name: "Team Rani" }));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("PATCH", "/api/v1/documents/doc-1", {
        row_version: 2,
        business_team_id: "team-rani",
      }),
    );
  });

  it("is read only for a person who may only look", async () => {
    render({ ...detail, allowed_actions: [] });
    expect(await screen.findByLabelText("Title")).toBeDisabled();
    expect(screen.getByLabelText("Team")).toHaveAttribute("aria-disabled", "true");
    expect(screen.queryByRole("button", { name: "New version" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download" })).toBeEnabled();
  });

  it("does not offer downloads of files with malware", async () => {
    render({
      ...detail,
      current_version: { ...detail.current_version!, status: "INFECTED", scan_status: "INFECTED" },
      versions: [{ ...detail.versions[0]!, status: "INFECTED", scan_status: "INFECTED", text_status: "PENDING" }],
    });
    expect(await screen.findByText(/contains malware/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Download version 1" })).toBeDisabled();
  });
});
