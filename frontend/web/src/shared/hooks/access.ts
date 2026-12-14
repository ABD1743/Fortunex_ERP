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

/** The teams a person may choose: their own, or every team when they work for all of them. */
export function useTeamChoices(): { mine: Team[]; choices: Team[] } {
  const api = useApi();
  const mine = useCompany().me?.teams ?? [];
  const all = useQuery({
    queryKey: ["access", "teams"],
    queryFn: ({ signal }) => api.get<Team[]>("/api/v1/access/teams", { signal }),
    staleTime: 10 * 60_000,
    enabled: mine.length === 0,
  });
  return { mine, choices: mine.length > 0 ? mine : (all.data ?? []) };
}
