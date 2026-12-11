import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, renderPage } from "@/test/render";

import { DocumentsPage } from "./DocumentsPage";
import { page, summary, types } from "./fixtures";

describe("DocumentsPage", () => {
  it("lists documents with type, references and status", async () => {
    const api = fakeApi({
      "/api/v1/documents/types": types,
      "/api/v1/documents/?page=1&status=ACTIVE": page([summary]),
    });
    renderPage(<DocumentsPage />, { api, path: "/documents" });

    const table = await screen.findByRole("table", { name: "Documents" });
    expect(within(table).getByRole("link", { name: "PO 4501234567" })).toHaveAttribute("href", "/documents/doc-1");
    expect(within(table).getByText("Buyer PO")).toBeInTheDocument();
    expect(within(table).getByText("PO 4501234567", { selector: ".MuiChip-label" })).toBeInTheDocument();
    expect(within(table).getByText("Ready")).toBeInTheDocument();
  });

  it("applies filters from the address", async () => {
    const api = fakeApi({
      "/api/v1/documents/types": types,
      "/api/v1/documents/?page=1&status=ACTIVE&doc_type=NONE&needs_review=true": page([]),
    });
    renderPage(<DocumentsPage />, { api, path: "/documents?type=NONE&review=1" });
    expect(await screen.findByText("No documents match.")).toBeInTheDocument();
  });
});
