import { ThemeProvider } from "@mui/material";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";

import { theme } from "@/design-system/theme";
import { ApiContext } from "@/shared/api/apiContext";
import type { ApiClient } from "@/shared/api/client";
import type { Me } from "@/shared/api/types";
import { CompanyContext } from "@/shared/hooks/companyContext";

export type FakeApi = ApiClient & {
  get: ReturnType<typeof vi.fn>;
  send: ReturnType<typeof vi.fn>;
  upload: ReturnType<typeof vi.fn>;
};

/** An ApiClient whose GET answers come from a path → body map (query string included). */
export function fakeApi(
  routes: Record<string, unknown>,
  send: (...args: unknown[]) => unknown = () => undefined,
  upload: (...args: unknown[]) => unknown = () => undefined,
): FakeApi {
  return {
    upload: vi.fn(async (...args: unknown[]) => upload(...args)),
    url: (path: string) => `https://api.test${path}`,
    get: vi.fn(async (path: string) => {
      if (!(path in routes)) throw new Error(`Unexpected GET ${path}`);
      return routes[path];
    }),
    send: vi.fn(async (...args: unknown[]) => send(...args)),
  } as FakeApi;
}

/** A person who may do everything these pages offer, member of Team Rani. */
export const me: Me = {
  id: "u-1",
  email: "merchant@fortunex.example",
  display_name: "Test Merchant",
  job_title: "Merchandiser",
  group_id: "g-1",
  active_company_id: "co-fx",
  companies: [],
  roles: [{ code: "MERCHANT", name: "Merchant" }],
  permissions: [
    "documents.view",
    "documents.upload",
    "documents.manage",
    "ai.view_drafts",
    "ai.review_buyer_po",
    "ai.run_extraction",
    "ai.manage_automation",
    "rules.manage_settings",
    "approvals.manage_policies",
    "masters.edit_parties",
    "masters.merge_parties",
    "masters.edit_seasons",
    "masters.manage_currencies",
    "masters.manage_company_banks",
    "masters.verify_company_banks",
    "masters.view_bank_numbers",
  ],
  teams: [{ id: "team-rani", code: "RANI", name: "Team Rani" }],
  needs_attention: [],
};

/** Render a page inside the providers the app uses, at ``path`` matched by ``pattern``. */
export function renderPage(
  ui: ReactElement,
  {
    api,
    path = "/",
    pattern = "*",
    otherRoutes = {},
    as = {},
  }: {
    api: ApiClient;
    path?: string;
    pattern?: string;
    otherRoutes?: Record<string, ReactElement>;
    as?: Partial<Me>;
  },
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const person = { ...me, ...as };
  const company = {
    me: person,
    isLoading: false,
    error: null,
    companies: person.companies,
    activeCompany: person.companies.find((c) => c.id === person.active_company_id),
    selectCompany: vi.fn(),
  };
  return render(
    <ThemeProvider theme={theme}>
      <QueryClientProvider client={client}>
        <ApiContext.Provider value={api}>
          <CompanyContext.Provider value={company}>
            <MemoryRouter initialEntries={[path]}>
              <Routes>
                <Route path={pattern} element={ui} />
                {Object.entries(otherRoutes).map(([route, element]) => (
                  <Route key={route} path={route} element={element} />
                ))}
              </Routes>
            </MemoryRouter>
          </CompanyContext.Provider>
        </ApiContext.Provider>
      </QueryClientProvider>
    </ThemeProvider>,
  );
}
