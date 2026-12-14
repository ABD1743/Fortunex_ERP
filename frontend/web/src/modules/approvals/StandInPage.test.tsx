import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, me, renderPage } from "@/test/render";

import { StandInPage } from "./StandInPage";
import type { StandIn, StandInOptions } from "./standIn";

const BASE = "/api/v1/access/delegations";
const person = (id: string, display_name: string) => ({ id, display_name, job_title: "" });
const page = <T,>(results: T[]) => ({ count: results.length, next: null, previous: null, results });
const options: StandInOptions = {
  max_days: 60,
  can_manage: false,
  approvers: [],
  roles: [{ code: "BUSINESS_HEAD", name: "Business Head" }],
  companies: [{ id: "co-fx", code: "FX", name: "Fortunex Limited" }],
  people: [person("u-2", "Other Head")],
};
const row: StandIn = {
  id: "d-1",
  delegator: person(me.id, me.display_name),
  delegate: person("u-2", "Other Head"),
  role: null,
  company: null,
  starts_on: "2026-12-14",
  ends_on: "2026-12-20",
  reason: "Annual leave",
  status: "ACTIVE",
  can_end: true,
  revoked_at: null,
  revoke_reason: "",
  row_version: 1,
};
const routes = (rows: StandIn[], offered: StandInOptions) => ({
  [`${BASE}?page_size=200&open=true`]: page(rows),
  [`${BASE}/options`]: offered,
});

describe("StandInPage", () => {
  it("hands approvals to a colleague", async () => {
    const api = fakeApi(routes([], options), () => row);
    renderPage(<StandInPage />, { api });
    fireEvent.click(await screen.findByRole("button", { name: "Stand-in for me" }));
    const dialog = screen.getByRole("dialog");
    const save = within(dialog).getByRole("button", { name: "Hand over approvals" });
    expect(save).toBeDisabled();

    fireEvent.mouseDown(within(dialog).getByRole("combobox", { name: /Stand-in/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Other Head" }));
    fireEvent.change(within(dialog).getByLabelText(/First day/), { target: { value: "2030-01-10" } });
    fireEvent.change(within(dialog).getByLabelText(/Last day/), { target: { value: "2030-01-15" } });
    fireEvent.change(within(dialog).getByLabelText(/Reason/), { target: { value: "Annual leave" } });
    expect(within(dialog).getByLabelText(/Last day/)).toHaveAttribute("max", "2030-03-11");
    fireEvent.click(save);

    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("POST", BASE, {
        delegator_id: null,
        delegate_id: "u-2",
        role: null,
        company_id: null,
        starts_on: "2030-01-10",
        ends_on: "2030-01-15",
        reason: "Annual leave",
      }),
    );
  });

  it("ends a stand-in with a reason", async () => {
    const api = fakeApi(routes([row], options), () => ({ ...row, status: "ENDED" }));
    renderPage(<StandInPage />, { api });
    expect(await screen.findByText("Me")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "End" }));
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Back at work" } });
    fireEvent.click(screen.getByRole("button", { name: "End now" }));
    await waitFor(() =>
      expect(api.send).toHaveBeenCalledWith("POST", `${BASE}/d-1/end`, { row_version: 1, reason: "Back at work" }),
    );
  });

  it("explains itself to someone who approves nothing", async () => {
    const api = fakeApi(routes([], { ...options, roles: [], companies: [], people: [] }));
    renderPage(<StandInPage />, { api });
    expect(await screen.findByText(/You approve no documents/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Stand-in for me" })).not.toBeInTheDocument();
  });

  it("lets who may arrange it choose the approver first", async () => {
    const api = fakeApi(routes([], { ...options, roles: [], companies: [], people: [], can_manage: true, approvers: [person("u-3", "Ill Head")] }));
    renderPage(<StandInPage />, { api });
    fireEvent.click(await screen.findByRole("button", { name: "For an approver" }));
    expect(screen.getByRole("combobox", { name: /^Stand-in/ })).toBeDisabled();
    expect(screen.getByRole("combobox", { name: /Approver who is away/ })).toBeEnabled();
  });
});
