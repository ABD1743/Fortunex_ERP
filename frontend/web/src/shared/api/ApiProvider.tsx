import { InteractionRequiredAuthError } from "@azure/msal-browser";
import { useMsal } from "@azure/msal-react";
import { type ReactNode, useMemo } from "react";

import type { AppConfig } from "@/app/config";

import { activeCompanyStore } from "./activeCompanyStore";
import { ApiContext } from "./apiContext";
import { createApiClient } from "./client";

export function ApiProvider({ config, children }: { config: AppConfig; children: ReactNode }) {
  const { instance } = useMsal();

  const client = useMemo(
    () =>
      createApiClient({
        baseUrl: config.apiBaseUrl,
        getCompanyId: activeCompanyStore.get,
        getToken: async () => {
          const account = instance.getActiveAccount() ?? instance.getAllAccounts()[0];
          if (!account) throw new Error("No signed-in account");
          const request = { scopes: [config.apiScope], account };
          try {
            return (await instance.acquireTokenSilent(request)).accessToken;
          } catch (error) {
            if (error instanceof InteractionRequiredAuthError) {
              await instance.acquireTokenRedirect(request);
            }
            throw error;
          }
        },
      }),
    [config, instance],
  );

  return <ApiContext.Provider value={client}>{children}</ApiContext.Provider>;
}
