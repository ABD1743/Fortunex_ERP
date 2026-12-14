import { useQuery } from "@tanstack/react-query";
import { useCallback } from "react";

import { useApi } from "@/shared/api/apiContext";
import type { Team } from "@/shared/api/types";

import { useCompany } from "./companyContext";

/**
 * What the signed-in person may do in the active company. Only to leave out buttons and menus that
 * would be refused anyway: the server checks every call.
 */
export function useAccess() {
  const { me } = useCompany();
  const can = useCallback((permission: string) => me?.permissions.includes(permission) ?? false, [me]);
  return { can };
}

/**
 * The teams to choose from: those for which the person holds one of the permissions in the active
 * company, as the server will check it. ``mine`` are the ones among them they are a member of.
 */
export function useTeamChoices(...permissions: string[]): { mine: Team[]; choices: Team[] } {
  const api = useApi();
  const { me } = useCompany();
  const wanted = permissions.join(",");
  const { data: choices = [] } = useQuery({
    queryKey: ["access", "teams", wanted, me?.active_company_id],
    queryFn: ({ signal }) => api.get<Team[]>(`/api/v1/access/teams?for=${wanted}`, { signal }),
    staleTime: 10 * 60_000,
  });
  return { mine: (me?.teams ?? []).filter((t) => choices.some((c) => c.id === t.id)), choices };
}
