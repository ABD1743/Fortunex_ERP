import { ThemeProvider } from "@mui/material";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";

import { theme } from "@/design-system/theme";
import { ApiContext } from "@/shared/api/apiContext";
import type { ApiClient } from "@/shared/api/client";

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

/** Render a page inside the providers the app uses, at ``path`` matched by ``pattern``. */
export function renderPage(
  ui: ReactElement,
  {
    api,
    path = "/",
    pattern = "*",
    otherRoutes = {},
  }: { api: ApiClient; path?: string; pattern?: string; otherRoutes?: Record<string, ReactElement> },
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <ThemeProvider theme={theme}>
      <QueryClientProvider client={client}>
        <ApiContext.Provider value={api}>
          <MemoryRouter initialEntries={[path]}>
            <Routes>
              <Route path={pattern} element={ui} />
              {Object.entries(otherRoutes).map(([route, element]) => (
                <Route key={route} path={route} element={element} />
              ))}
            </Routes>
          </MemoryRouter>
        </ApiContext.Provider>
      </QueryClientProvider>
    </ThemeProvider>,
  );
}
