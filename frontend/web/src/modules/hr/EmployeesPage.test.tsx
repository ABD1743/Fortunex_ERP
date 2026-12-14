import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, me, renderPage } from "@/test/render";

import type { Employee } from "./api";
import { EmployeesPage } from "./EmployeesPage";

const asha: Employee = {
  id: "e-1",
  employee_no: "200101",
  full_name: "Asha Rao",
  position: "Merchandiser",
  department: "Merchandising",
  section: "Rani Team",
  employment_status: "Permanent",
  joined_on: "2020-01-05",
  work_email: "asha@fx.example",
  reports_to: "Rani Head",
  sign_in: "READY",
  last_seen_at: null,
  is_me: false,
};
const driver: Employee = { ...asha, id: "e-2", employee_no: "200104", full_name: "A Driver", work_email: "", sign_in: "NO_LOGIN" };
const myself: Employee = { ...asha, id: "e-3", employee_no: "200103", full_name: "Admin", is_me: true };
const routes = {
  "/api/v1/hr/employees?page=1": { count: 3, next: null, previous: null, results: [asha, driver, myself] },
  "/api/v1/hr/departments": { departments: ["Merchandising"] },
};

describe("EmployeesPage", () => {
  it("lets IT make a first password and shows it once", async () => {
    const api = fakeApi(routes, () => ({ sign_in_name: "200101", password: "abcd-efgh-jkmn-pqrs", valid_until: "2026-12-28T10:00:00Z" }));
    renderPage(<EmployeesPage />, { api, as: { permissions: [...me.permissions, "hr.issue_passwords"] } });
    fireEvent.click(await screen.findByRole("button", { name: "New first password for Asha Rao" }));
    expect(screen.queryByRole("button", { name: "New first password for A Driver" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New first password for Admin" })).not.toBeInTheDocument();
    expect(api.send).not.toHaveBeenCalled(); // it asks first
    fireEvent.click(screen.getByRole("button", { name: "Make password" }));
    expect(await screen.findByText("abcd-efgh-jkmn-pqrs")).toBeInTheDocument();
    expect(api.send).toHaveBeenCalledWith("POST", "/api/v1/hr/employees/e-1/first-password");
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByText("abcd-efgh-jkmn-pqrs")).not.toBeInTheDocument());
  });

  it("only shows the register to others", async () => {
    renderPage(<EmployeesPage />, { api: fakeApi(routes) });
    expect(await screen.findByText("Asha Rao")).toBeInTheDocument();
    expect(screen.getByText("No login")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /New first password/ })).not.toBeInTheDocument();
  });
});
