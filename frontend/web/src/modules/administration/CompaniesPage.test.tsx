import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { currencies, page } from "@/modules/masters/fixtures";
import { fakeApi, renderPage } from "@/test/render";

import type { BankAccount } from "./bankAccounts";
import { CompaniesPage } from "./CompaniesPage";

const company = (id: string, code: string, legal_name: string) => ({
  id,
  code,
  legal_name,
  short_name: "",
  doc_prefix: code,
  country_code: "HK",
  functional_currency: "USD",
  fiscal_year_start_month: 4,
  timezone: "Asia/Hong_Kong",
  is_active: true,
});

const account: BankAccount = {
  id: "b-1",
  company_id: "c-1",
  company_code: "FX",
  company_name: "Fortunex Limited",
  bank_code: "FRSTHKHH",
  bank_name: "First Bank Limited",
  beneficiary_name: "Fortunex Limited",
  branch_name: "",
  bank_address: "1 Any Street, Hong Kong",
  swift_code: "FRSTHKHH",
  account_no_masked: "•••• 8999",
  iban_masked: "",
  numbers_differ: false,
  currency: null,
  purpose: "BOTH",
  is_default_collection: false,
  is_active: true,
  details_changed_by: "Accounts Head",
  entered_by_me: false,
  verified_by: null,
  verified_at: null,
  row_version: 3,
};

const URL = "/api/v1/masters/company-banks";

function render(changes: Partial<BankAccount> = {}) {
  const api = fakeApi(
    {
      "/api/v1/tenancy/companies": page([
        company("c-1", "FX", "Fortunex Limited"),
        company("c-2", "HL", "Hopelink Trading Limited"),
      ]),
      [URL]: [{ ...account, ...changes }],
      "/api/v1/masters/currencies?active=true": currencies,
    },
    (_method, path) => (String(path).endsWith("/numbers") ? { account_no: "012-345678-999", iban: "" } : {}),
  );
  renderPage(<CompaniesPage />, { api });
  return api;
}

describe("CompaniesPage", () => {
  it("shows each company with its banks, masked until somebody asks", async () => {
    const api = render();
    const fx = await screen.findByRole("region", { name: "Fortunex Limited" });
    expect(within(fx).getByText("•••• 8999")).toBeInTheDocument();
    expect(within(fx).getByText("Waiting for check")).toBeInTheDocument();
    const hl = screen.getByRole("region", { name: "Hopelink Trading Limited" });
    expect(within(hl).getByText("No bank account entered yet.")).toBeInTheDocument();

    fireEvent.click(within(fx).getByRole("button", { name: "Show number of First Bank Limited" }));
    expect(await within(fx).findByText("012-345678-999")).toBeInTheDocument();
    expect(api.send).toHaveBeenCalledWith("POST", `${URL}/b-1/numbers`);
    fireEvent.click(within(fx).getByRole("button", { name: "Hide number of First Bank Limited" }));
    await waitFor(() => expect(within(fx).queryByText("012-345678-999")).not.toBeInTheDocument());
  });

  it("asks for the comparison before it verifies", async () => {
    const api = render();
    fireEvent.click(await screen.findByRole("button", { name: "Verify First Bank Limited" }));
    expect(api.send).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "I compared them" }));
    await waitFor(() => expect(api.send).toHaveBeenCalledWith("POST", `${URL}/b-1/verify`, { row_version: 3 }));
  });

  it("does not let the person who entered an account verify it", async () => {
    render({ entered_by_me: true });
    expect(await screen.findByRole("button", { name: "Verify First Bank Limited" })).toBeDisabled();
  });

  it("warns when number and IBAN do not belong together", async () => {
    render({ numbers_differ: true, iban_masked: "•••• 5432" });
    expect(await screen.findByText(/does not contain this account number/)).toBeInTheDocument();
  });

  it("keeps the stored number when the box stays empty", async () => {
    const api = render();
    fireEvent.click(await screen.findByRole("button", { name: "Change First Bank Limited" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Stored: •••• 8999. Leave empty to keep it.")).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText("Branch"), { target: { value: "Central" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.send).toHaveBeenCalled());
    const [method, path, body] = api.send.mock.calls[0] as [string, string, Record<string, unknown>];
    expect([method, path]).toEqual(["PATCH", `${URL}/b-1`]);
    expect(body).toMatchObject({ row_version: 3, branch_name: "Central", currency: null });
    expect(body).not.toHaveProperty("account_no");
    expect(body).not.toHaveProperty("iban");
  });
});
