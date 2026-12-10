import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useApi } from "@/shared/api/apiContext";
import type { Page } from "@/shared/api/types";

import type {
  ApprovalActionName,
  ApprovalBox,
  ApprovalPolicy,
  ApprovalRequestDetail,
  ApprovalRequestSummary,
  InboxItem,
  RequestStatus,
} from "./types";

const BASE = "/api/v1/approvals";

export const approvalKeys = {
  all: ["approvals"] as const,
  inbox: (page: number) => ["approvals", "inbox", page] as const,
  list: (box: ApprovalBox, status: RequestStatus | "", page: number) => ["approvals", "requests", box, status, page] as const,
  detail: (id: string) => ["approvals", "request", id] as const,
  policies: ["approvals", "policies"] as const,
};

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export function useInbox(page: number) {
  const api = useApi();
  return useQuery({
    queryKey: approvalKeys.inbox(page),
    queryFn: ({ signal }) => api.get<Page<InboxItem>>(`${BASE}/inbox${query({ page })}`, { signal }),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  });
}

export function useApprovalRequests(box: ApprovalBox, status: RequestStatus | "", page: number) {
  const api = useApi();
  return useQuery({
    queryKey: approvalKeys.list(box, status, page),
    queryFn: ({ signal }) =>
      api.get<Page<ApprovalRequestSummary>>(`${BASE}/requests${query({ box, status, page })}`, { signal }),
    placeholderData: keepPreviousData,
  });
}

export function useApprovalRequest(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: approvalKeys.detail(id),
    queryFn: ({ signal }) => api.get<ApprovalRequestDetail>(`${BASE}/requests/${encodeURIComponent(id)}`, { signal }),
  });
}

export interface DecisionInput {
  action: ApprovalActionName;
  rowVersion: number;
  comment: string;
}

/** Approve / reject / return / withdraw. On success every approval list is refreshed. */
export function useApprovalDecision(id: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ action, rowVersion, comment }: DecisionInput) =>
      api.send<ApprovalRequestDetail>("POST", `${BASE}/requests/${encodeURIComponent(id)}/${action}`, {
        row_version: rowVersion,
        comment,
      }),
    onSuccess: (detail) => {
      client.setQueryData(approvalKeys.detail(id), detail);
      void client.invalidateQueries({ queryKey: approvalKeys.all });
    },
  });
}

export function useApprovalPolicies() {
  const api = useApi();
  return useQuery({
    queryKey: approvalKeys.policies,
    queryFn: ({ signal }) => api.get<Page<ApprovalPolicy>>(`${BASE}/policies${query({ page_size: 200 })}`, { signal }),
  });
}
