import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useApi } from "@/shared/api/apiContext";
import type { Page } from "@/shared/api/types";

/** Stand-ins for approvers (API tag "access"): approvals only, for a limited time. */
export interface PersonRef {
  id: string;
  display_name: string;
  job_title: string;
}

export interface StandIn {
  id: string;
  delegator: PersonRef;
  delegate: PersonRef;
  role: { code: string; name: string } | null;
  company: { id: string; code: string; name: string } | null;
  starts_on: string;
  ends_on: string;
  reason: string;
  status: "PLANNED" | "ACTIVE" | "OVER" | "ENDED";
  can_end: boolean;
  revoked_at: string | null;
  revoke_reason: string;
  row_version: number;
}

export interface StandInOptions {
  max_days: number;
  can_manage: boolean;
  approvers: PersonRef[];
  roles: { code: string; name: string }[];
  companies: { id: string; code: string; name: string }[];
  people: PersonRef[];
}

export interface StandInInput {
  delegator_id: string | null;
  delegate_id: string;
  role: string | null;
  company_id: string | null;
  starts_on: string;
  ends_on: string;
  reason: string;
}

const BASE = "/api/v1/access/delegations";
const KEY = ["access", "delegations"] as const;

export function useStandIns(openOnly: boolean) {
  const api = useApi();
  return useQuery({
    queryKey: [...KEY, "list", openOnly],
    queryFn: ({ signal }) => api.get<Page<StandIn>>(`${BASE}?page_size=200${openOnly ? "&open=true" : ""}`, { signal }),
  });
}

/** What can be handed over and to whom; the people offered depend on the approver, role and company. */
export function useStandInOptions(delegatorId: string, role: string, companyId: string) {
  const api = useApi();
  const params = new URLSearchParams();
  if (delegatorId) params.set("delegator_id", delegatorId);
  if (role) params.set("role", role);
  if (companyId) params.set("company_id", companyId);
  const search = params.toString();
  return useQuery({
    queryKey: [...KEY, "options", search],
    queryFn: ({ signal }) => api.get<StandInOptions>(`${BASE}/options${search ? `?${search}` : ""}`, { signal }),
    placeholderData: (previous) => previous,
  });
}

function useChange<T>(mutationFn: (input: T) => Promise<StandIn>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: KEY });
      void client.invalidateQueries({ queryKey: ["approvals"] });
    },
  });
}

export function useCreateStandIn() {
  const api = useApi();
  return useChange((input: StandInInput) => api.send<StandIn>("POST", BASE, input));
}

export function useEndStandIn() {
  const api = useApi();
  return useChange(({ row, reason }: { row: StandIn; reason: string }) =>
    api.send<StandIn>("POST", `${BASE}/${row.id}/end`, { row_version: row.row_version, reason }),
  );
}
