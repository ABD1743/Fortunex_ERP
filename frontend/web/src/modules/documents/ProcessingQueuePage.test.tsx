import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ApiProblem } from "@/shared/api/problem";
import { fakeApi, renderPage } from "@/test/render";

import { failedJob, page } from "./fixtures";
import { ProcessingQueuePage } from "./ProcessingQueuePage";

describe("ProcessingQueuePage", () => {
  it("lists failed jobs with their error", async () => {
    const api = fakeApi({ "/api/v1/documents/queue?page=1&status=FAILED": page([failedJob]) });
    renderPage(<ProcessingQueuePage />, { api, path: "/documents/queue" });
    const table = await screen.findByRole("table", { name: "Processing jobs" });
    expect(within(table).getByText("Malware scan")).toBeInTheDocument();
    expect(within(table).getByText("ScanUnavailable: ClamAV not reachable")).toBeInTheDocument();
  });

  it("explains the permission when it is missing", async () => {
    const api = fakeApi({});
    api.get.mockRejectedValue(new ApiProblem({ status: 403, code: "permission_denied", title: "No" }));
    renderPage(<ProcessingQueuePage />, { api, path: "/documents/queue" });
    expect(await screen.findByText(/documents.manage permission/)).toBeInTheDocument();
  });
});
