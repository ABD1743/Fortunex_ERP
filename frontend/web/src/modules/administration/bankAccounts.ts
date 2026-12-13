import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useApi } from "@/shared/api/apiContext";
import type { Company, Page } from "@/shared/api/types";

export type BankPurpose = "COLLECTION" | "PAYMENT" | "BOTH";

/** A company's bank account. Numbers arrive masked; the full ones only through `useBankNumbers`. */
export interface BankAccount {
  id: string;
  company_id: string;
  company_code: string;
  company_name: string;
  bank_code: string;
  bank_name: string;
  beneficiary_name: string;
  branch_name: string;
  bank_address: string;
  swift_code: string;
  account_no_masked: string;
  iban_masked: string;
  /** The IBAN does not contain the account number: one of them is probably wrong. */
  numbers_differ: boolean;
  currency: string | null;
  purpose: BankPurpose;
  is_default_collection: boolean;
  is_active: boolean;
  details_changed_by: string;
  entered_by_me: boolean;
  verified_by: string | null;
  verified_at: string | null;
  row_version: number;
}

export interface BankAccountInput {
  bank_name: string;
  swift_code: string;
  beneficiary_name: string;
  branch_name: string;
  bank_address: string;
  /** Left out when the stored number stays. */
  account_no?: string;
  iban?: string;
  currency: string | null;
  purpose: BankPurpose;
  is_default_collection: boolean;
  is_active: boolean;
}

export const PURPOSES: Record<BankPurpose, string> = {
  BOTH: "Receive and pay",
  COLLECTION: "Receive from buyers",
  PAYMENT: "Pay suppliers",
};

const URL = "/api/v1/masters/company-banks";
const KEY = ["masters", "company-banks"] as const;

export function useCompanies() {
  const api = useApi();
  return useQuery({
    queryKey: ["tenancy", "companies"],
    queryFn: ({ signal }) => api.get<Page<Company>>("/api/v1/tenancy/companies", { signal }),
  });
}

export function useBankAccounts() {
  const api = useApi();
  return useQuery({ queryKey: KEY, queryFn: ({ signal }) => api.get<BankAccount[]>(URL, { signal }) });
}

export function useSaveBankAccount(companyId: string, account?: BankAccount) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: BankAccountInput) =>
      account
        ? api.send<BankAccount>("PATCH", `${URL}/${account.id}`, { row_version: account.row_version, ...input })
        : api.send<BankAccount>("POST", URL, { company_id: companyId, ...input }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}

export function useVerifyBankAccount() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (account: BankAccount) =>
      api.send<BankAccount>("POST", `${URL}/${account.id}/verify`, { row_version: account.row_version }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}

/** The full numbers. Each call is recorded, so it is made only when somebody asks, and not cached. */
export function useBankNumbers() {
  const api = useApi();
  return useMutation({
    mutationFn: (account: BankAccount) =>
      api.send<{ account_no: string; iban: string }>("POST", `${URL}/${account.id}/numbers`),
    gcTime: 0,
  });
}
