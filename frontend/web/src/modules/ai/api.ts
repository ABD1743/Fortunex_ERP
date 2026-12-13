import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useApi } from "@/shared/api/apiContext";
import type { Page } from "@/shared/api/types";

import type {
  AiStatus,
  AutomationPolicy,
  BusinessRule,
  CompanySetting,
  DraftChange,
  DraftDetail,
  DraftSummary,
  ExtractionRun,
  Level,
} from "./types";

const BASE = "/api/v1/ai";
const POLL_MS = 5000;

export const aiKeys = {
  all: ["ai"] as const,
  status: ["ai", "status"] as const,
  drafts: (filters: DraftFilters, page: number) => ["ai", "drafts", filters, page] as const,
  draft: (id: string) => ["ai", "draft", id] as const,
  runs: (status: string, page: number) => ["ai", "runs", status, page] as const,
  settings: ["ai", "settings"] as const,
  policies: ["ai", "policies"] as const,
  rules: ["rules"] as const,
};

export interface DraftFilters {
  status: string; // comma-separated
  band: string;
  search: string;
  document?: string;
}

export function useAiStatus() {
  const api = useApi();
  return useQuery({
    queryKey: aiKeys.status,
    queryFn: ({ signal }) => api.get<AiStatus>(`${BASE}/status`, { signal }),
    staleTime: 60_000,
  });
}

export function useDrafts(filters: DraftFilters, page: number) {
  const api = useApi();
  const params = new URLSearchParams({ page: String(page) });
  if (filters.status) params.set("status", filters.status);
  if (filters.band) params.set("band", filters.band);
  if (filters.search.trim()) params.set("q", filters.search.trim());
  if (filters.document) params.set("document", filters.document);
  return useQuery({
    queryKey: aiKeys.drafts(filters, page),
    queryFn: ({ signal }) => api.get<Page<DraftSummary>>(`${BASE}/drafts?${params.toString()}`, { signal }),
    placeholderData: keepPreviousData,
  });
}

export function useRuns(status: string, page: number) {
  const api = useApi();
  const params = new URLSearchParams({ page: String(page) });
  if (status) params.set("status", status);
  return useQuery({
    queryKey: aiKeys.runs(status, page),
    queryFn: ({ signal }) => api.get<Page<ExtractionRun>>(`${BASE}/runs?${params.toString()}`, { signal }),
    placeholderData: keepPreviousData,
    refetchInterval: (query) =>
      query.state.data?.results.some((r) => r.status === "QUEUED" || r.status === "RUNNING") ? POLL_MS : false,
  });
}

export function useDraft(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: aiKeys.draft(id),
    queryFn: ({ signal }) => api.get<DraftDetail>(`${BASE}/drafts/${encodeURIComponent(id)}`, { signal }),
  });
}

function useDraftMutation<T>(id: string, send: (input: T) => Promise<DraftDetail>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: send,
    onSuccess: (draft) => {
      client.setQueryData(aiKeys.draft(id), draft);
      void client.invalidateQueries({ queryKey: ["ai", "drafts"] });
    },
  });
}

export function useCorrectDraft(id: string) {
  const api = useApi();
  return useDraftMutation(id, (input: { row_version: number; changes: DraftChange[] }) =>
    api.send<DraftDetail>("PATCH", `${BASE}/drafts/${encodeURIComponent(id)}`, input),
  );
}

export function useSubmitDraft(id: string) {
  const api = useApi();
  return useDraftMutation(id, (rowVersion: number) =>
    api.send<DraftDetail>("POST", `${BASE}/drafts/${encodeURIComponent(id)}/submit`, { row_version: rowVersion }),
  );
}

/** Judge the draft again, e.g. after its buyer was added to the master data. */
export function useRecheckDraft(id: string) {
  const api = useApi();
  return useDraftMutation(id, (rowVersion: number) =>
    api.send<DraftDetail>("POST", `${BASE}/drafts/${encodeURIComponent(id)}/recheck`, { row_version: rowVersion }),
  );
}

export function useRejectDraft(id: string) {
  const api = useApi();
  return useDraftMutation(id, (input: { row_version: number; reason: string }) =>
    api.send<DraftDetail>("POST", `${BASE}/drafts/${encodeURIComponent(id)}/reject`, input),
  );
}

/** Queue a new extraction of a document version (ai.run_extraction). */
export function useRequestExtraction() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (versionId: string) =>
      api.send<ExtractionRun>("POST", `${BASE}/versions/${encodeURIComponent(versionId)}/extract`),
    onSuccess: () => void client.invalidateQueries({ queryKey: aiKeys.all }),
  });
}

export function useAiSettings() {
  const api = useApi();
  return useQuery({
    queryKey: aiKeys.settings,
    queryFn: ({ signal }) => api.get<CompanySetting>(`${BASE}/settings`, { signal }),
  });
}

export function useUpdateAiSettings() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { row_version: number | null; ai_enabled: boolean; monthly_budget_usd: string | null }) =>
      api.send<CompanySetting>("PUT", `${BASE}/settings`, input),
    onSuccess: (setting) => {
      client.setQueryData(aiKeys.settings, setting);
      void client.invalidateQueries({ queryKey: aiKeys.status });
    },
  });
}

export function usePolicies() {
  const api = useApi();
  return useQuery({
    queryKey: aiKeys.policies,
    queryFn: ({ signal }) => api.get<AutomationPolicy[]>(`${BASE}/policies`, { signal }),
  });
}

export function useUpdatePolicy() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      doc_type,
      ...body
    }: {
      doc_type: string;
      level: Level;
      green_threshold: number;
      amber_threshold: number;
      note: string;
    }) => api.send<AutomationPolicy>("PUT", `${BASE}/policies/${encodeURIComponent(doc_type)}`, body),
    onSuccess: () => void client.invalidateQueries({ queryKey: aiKeys.policies }),
  });
}

export function useBusinessRules() {
  const api = useApi();
  return useQuery({
    queryKey: aiKeys.rules,
    queryFn: ({ signal }) => api.get<BusinessRule[]>("/api/v1/rules/", { signal }),
  });
}

export function useUpdateRule() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ code, ...body }: { code: string; enabled: boolean; params: Record<string, unknown>; note: string }) =>
      api.send<BusinessRule>("PUT", `/api/v1/rules/${encodeURIComponent(code)}`, body),
    onSuccess: () => void client.invalidateQueries({ queryKey: aiKeys.rules }),
  });
}
