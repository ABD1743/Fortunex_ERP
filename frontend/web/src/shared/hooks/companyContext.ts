import { createContext, useContext } from "react";

import type { Company, Me } from "@/shared/api/types";

export interface CompanyState {
  me: Me | undefined;
  isLoading: boolean;
  error: unknown;
  companies: Company[];
  activeCompany: Company | undefined;
  selectCompany: (companyId: string) => void;
}

export const CompanyContext = createContext<CompanyState | null>(null);

export function useCompany(): CompanyState {
  const state = useContext(CompanyContext);
  if (!state) throw new Error("useCompany must be used inside <CompanyProvider>");
  return state;
}
