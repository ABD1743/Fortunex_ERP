import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, renderPage } from "@/test/render";

import { batch, page, types } from "./fixtures";
import { UploadCenterPage } from "./UploadCenterPage";

const routes = {
  "/api/v1/documents/types": types,
  "/api/v1/documents/intake?page=1": page([]),
  "/api/v1/documents/intake/batch-1": batch,
};

function pdf(name: string, size = 10): File {
  return new File([new Uint8Array(size)], name, { type: "application/pdf" });
}

describe("UploadCenterPage", () => {
  it("uploads dropped files with the chosen type and shows the result", async () => {
    const api = fakeApi(routes, undefined, () => batch);
    renderPage(<UploadCenterPage />, { api, path: "/documents/upload" });

    fireEvent.drop(screen.getByTestId("drop-zone"), { dataTransfer: { files: [pdf("PO 4501234567.pdf"), pdf("invoice.pdf")] } });
    const list = screen.getByRole("list", { name: "Files to upload" });
    expect(within(list).getByText("PO 4501234567.pdf")).toBeInTheDocument();

    fireEvent.mouseDown(await screen.findByLabelText("Document type"));
    fireEvent.click(await screen.findByRole("option", { name: "Buyer PO" }));
    fireEvent.click(screen.getByRole("button", { name: "Upload 2 files" }));

    const result = await screen.findByRole("table", { name: "Upload result" });
    expect(within(result).getByText("Refused")).toBeInTheDocument();
    expect(within(result).getByText("'invoice.pdf' is not really a .pdf file.")).toBeInTheDocument();
    expect(within(result).getByRole("link", { name: "PO 4501234567.pdf" })).toHaveAttribute("href", "/documents/doc-1");

    const [path, form] = api.upload.mock.calls[0]! as [string, FormData];
    expect(path).toBe("/api/v1/documents/intake");
    expect(form.getAll("files")).toHaveLength(2);
    expect(form.get("doc_type")).toBe("BUYER_PO");
    expect(form.get("business_team_id")).toBe("team-rani"); // the only team of the person
  });

  it("refuses unsupported and empty files before sending", async () => {
    const api = fakeApi(routes);
    renderPage(<UploadCenterPage />, { api, path: "/documents/upload" });

    fireEvent.change(screen.getByTestId("file-input"), {
      target: { files: [new File(["MZ"], "setup.exe"), new File([], "empty.pdf")] },
    });
    expect(await screen.findByText("This file type is not accepted.")).toBeInTheDocument();
    expect(screen.getByText("The file is empty.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Upload/ })).toBeDisabled();
  });

  it("lets a file be removed from the selection", async () => {
    const api = fakeApi(routes);
    renderPage(<UploadCenterPage />, { api, path: "/documents/upload" });
    fireEvent.drop(screen.getByTestId("drop-zone"), { dataTransfer: { files: [pdf("a.pdf")] } });
    fireEvent.click(screen.getByRole("button", { name: "Remove a.pdf" }));
    expect(screen.queryByRole("list", { name: "Files to upload" })).not.toBeInTheDocument();
  });
});
