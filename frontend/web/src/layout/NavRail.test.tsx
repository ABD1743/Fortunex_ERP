import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { HomePage } from "@/modules/home/HomePage";
import { fakeApi, renderPage } from "@/test/render";

import { NavRail } from "./NavRail";

const labels = () => screen.getAllByRole("link").map((l) => l.getAttribute("aria-label"));

describe("NavRail", () => {
  it("lists only what the person can open", () => {
    renderPage(<NavRail expanded overlay={false} onClose={vi.fn()} />, {
      api: fakeApi({}),
      as: { permissions: ["documents.view"] },
    });
    expect(labels()).toContain("Documents");
    expect(labels()).toContain("Approvals");
    for (const hidden of ["Document Inbox", "Upload Center", "AI automation", "Approval policies"])
      expect(labels()).not.toContain(hidden);
  });
});

describe("HomePage", () => {
  it("says what is missing before a person can work", () => {
    renderPage(<HomePage />, { api: fakeApi({}), as: { teams: [], needs_attention: ["no_team"] } });
    expect(screen.getByRole("alert")).toHaveTextContent("not in a business team yet");
  });
});
