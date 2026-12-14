import { type ReactNode, useMemo } from "react";

import { useAuth } from "@/shared/auth/authContext";

import { activeCompanyStore } from "./activeCompanyStore";
import { ApiContext } from "./apiContext";
import { createApiClient } from "./client";

export function ApiProvider({ baseUrl, children }: { baseUrl: string; children: ReactNode }) {
  const { getToken, onSessionEnded } = useAuth();
  const client = useMemo(
    () => createApiClient({ baseUrl, getCompanyId: activeCompanyStore.get, getToken, onUnauthorized: onSessionEnded }),
    [baseUrl, getToken, onSessionEnded],
  );
  return <ApiContext.Provider value={client}>{children}</ApiContext.Provider>;
}
