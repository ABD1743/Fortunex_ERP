import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useCallback, useMemo, useSyncExternalStore } from "react";

import { activeCompanyStore } from "@/shared/api/activeCompanyStore";
import { useApi } from "@/shared/api/apiContext";
import { ApiProblem } from "@/shared/api/problem";
import type { Me } from "@/shared/api/types";

import { CompanyContext, type CompanyState } from "./companyContext";

export function CompanyProvider({ children }: { children: ReactNode }) {
  const api = useApi();
  const queryClient = useQueryClient();
  const selected = useSyncExternalStore(activeCompanyStore.subscribe, activeCompanyStore.get);

  const meQuery = useQuery({
    queryKey: ["me", selected],
    queryFn: async ({ signal }) => {
      try {
        return await api.get<Me>("/api/v1/me", { signal });
      } catch (error) {
        // A remembered company the user no longer has access to: forget it, let the server choose.
        if (error instanceof ApiProblem && error.code === "company_not_accessible" && activeCompanyStore.get()) {
          activeCompanyStore.set(undefined);
          return api.get<Me>("/api/v1/me", { signal });
        }
        throw error;
      }
    },
    retry: (count, error) => !(error instanceof ApiProblem && error.status > 0 && error.status < 500) && count < 2,
  });

  const selectCompany = useCallback(
    (companyId: string) => {
      activeCompanyStore.set(companyId);
      void queryClient.invalidateQueries(); // every cached query belonged to the previous company
    },
    [queryClient],
  );

  const value = useMemo<CompanyState>(() => {
    const me = meQuery.data;
    const companies = me?.companies ?? [];
    const activeId = me?.active_company_id ?? undefined;
    return {
      me,
      isLoading: meQuery.isLoading,
      error: meQuery.error,
      companies,
      activeCompany: companies.find((c) => c.id === activeId),
      selectCompany,
    };
  }, [meQuery.data, meQuery.isLoading, meQuery.error, selectCompany]);

  return <CompanyContext.Provider value={value}>{children}</CompanyContext.Provider>;
}
