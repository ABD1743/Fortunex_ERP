import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useApi } from "@/shared/api/apiContext";
import type { Page } from "@/shared/api/types";

import { isInProgress } from "./format";
import type {
  DocumentDetail,
  DocumentSummary,
  DocumentType,
  DownloadLink,
  IntakeBatch,
  IntakeBatchDetail,
  IntakeItem,
  QueueJob,
  TextPreview,
} from "./types";

const BASE = "/api/v1/documents";
const POLL_MS = 3000;

export const documentKeys = {
  all: ["documents"] as const,
  types: ["documents", "types"] as const,
  list: (filters: DocumentFilters, page: number) => ["documents", "list", filters, page] as const,
  detail: (id: string) => ["documents", "detail", id] as const,
  text: (versionId: string) => ["documents", "text", versionId] as const,
  intake: (page: number) => ["documents", "intake", page] as const,
  batch: (id: string) => ["documents", "batch", id] as const,
  queue: (status: string, page: number) => ["documents", "queue", status, page] as const,
};

export interface DocumentFilters {
  docType: string;
  search: string;
  needsReview: boolean;
  /** A team id, or NONE for documents without a team. */
  team: string;
  status: "ACTIVE" | "ARCHIVED";
}

export function useDocumentTypes() {
  const api = useApi();
  return useQuery({
    queryKey: documentKeys.types,
    queryFn: ({ signal }) => api.get<DocumentType[]>(`${BASE}/types`, { signal }),
    staleTime: 10 * 60_000,
  });
}

export function useDocuments(filters: DocumentFilters, page: number) {
  const api = useApi();
  const params = new URLSearchParams({ page: String(page), status: filters.status });
  if (filters.docType) params.set("doc_type", filters.docType);
  if (filters.search.trim()) params.set("search", filters.search.trim());
  if (filters.team) params.set("team", filters.team);
  if (filters.needsReview) params.set("needs_review", "true");
  return useQuery({
    queryKey: documentKeys.list(filters, page),
    queryFn: ({ signal }) => api.get<Page<DocumentSummary>>(`${BASE}/?${params.toString()}`, { signal }),
    placeholderData: keepPreviousData,
    refetchInterval: (query) =>
      query.state.data?.results.some((d) => isInProgress(d.current_version?.status)) ? POLL_MS : false,
  });
}

export function useDocument(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: documentKeys.detail(id),
    queryFn: ({ signal }) => api.get<DocumentDetail>(`${BASE}/${encodeURIComponent(id)}`, { signal }),
    refetchInterval: (query) => (isInProgress(query.state.data?.current_version?.status) ? POLL_MS : false),
  });
}

export function useVersionText(versionId: string | null) {
  const api = useApi();
  return useQuery({
    queryKey: documentKeys.text(versionId ?? ""),
    queryFn: ({ signal }) => api.get<TextPreview>(`${BASE}/versions/${encodeURIComponent(versionId!)}/text`, { signal }),
    enabled: versionId !== null,
  });
}

export function useIntakeHistory(page: number) {
  const api = useApi();
  return useQuery({
    queryKey: documentKeys.intake(page),
    queryFn: ({ signal }) => api.get<Page<IntakeBatch>>(`${BASE}/intake?page=${page}`, { signal }),
    placeholderData: keepPreviousData,
  });
}

export function useIntakeBatch(id: string | null) {
  const api = useApi();
  return useQuery({
    queryKey: documentKeys.batch(id ?? ""),
    queryFn: ({ signal }) => api.get<IntakeBatchDetail>(`${BASE}/intake/${encodeURIComponent(id!)}`, { signal }),
    enabled: id !== null,
    refetchInterval: (query) =>
      query.state.data?.items.some((i) => isInProgress(i.version?.status)) ? POLL_MS : false,
  });
}

export function useQueue(status: string, page: number) {
  const api = useApi();
  const params = new URLSearchParams({ page: String(page) });
  if (status) params.set("status", status);
  return useQuery({
    queryKey: documentKeys.queue(status, page),
    queryFn: ({ signal }) => api.get<Page<QueueJob>>(`${BASE}/queue?${params.toString()}`, { signal }),
    placeholderData: keepPreviousData,
    refetchInterval: 10_000,
  });
}

export interface UploadInput {
  files: File[];
  docType: string;
  /** Empty: no team yet. */
  team: string;
  comment: string;
  onProgress?: (fraction: number) => void;
  signal?: AbortSignal;
}

export function useUpload() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ files, docType, team, comment, onProgress, signal }: UploadInput) => {
      const form = new FormData();
      for (const file of files) form.append("files", file, file.name);
      if (docType) form.append("doc_type", docType);
      form.append("business_team_id", team);
      if (comment.trim()) form.append("comment", comment.trim());
      return api.upload<IntakeBatchDetail>(`${BASE}/intake`, form, { onProgress, signal });
    },
    onSuccess: (batch) => {
      client.setQueryData(documentKeys.batch(batch.id), batch);
      void client.invalidateQueries({ queryKey: documentKeys.all });
    },
  });
}

export function useNewVersion(documentId: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ file, comment }: { file: File; comment: string }) => {
      const form = new FormData();
      form.append("file", file, file.name);
      if (comment.trim()) form.append("comment", comment.trim());
      return api.upload<IntakeItem>(`${BASE}/${encodeURIComponent(documentId)}/versions`, form);
    },
    onSuccess: () => void client.invalidateQueries({ queryKey: documentKeys.all }),
  });
}

export function useUpdateDocument(id: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (change: { row_version: number; title?: string; doc_type?: string; business_team_id?: string | null }) =>
      api.send<DocumentDetail>("PATCH", `${BASE}/${encodeURIComponent(id)}`, change),
    onSuccess: (document) => {
      client.setQueryData(documentKeys.detail(id), document);
      void client.invalidateQueries({ queryKey: ["documents", "list"] });
    },
  });
}

export function useArchiveDocument(id: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (rowVersion: number) =>
      api.send<DocumentDetail>("POST", `${BASE}/${encodeURIComponent(id)}/archive`, { row_version: rowVersion }),
    onSuccess: (document) => {
      client.setQueryData(documentKeys.detail(id), document);
      void client.invalidateQueries({ queryKey: ["documents", "list"] });
    },
  });
}

export function useRetryVersion(documentId: string) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (versionId: string) =>
      api.send<DocumentDetail>("POST", `${BASE}/versions/${encodeURIComponent(versionId)}/retry`),
    onSuccess: (document) => {
      client.setQueryData(documentKeys.detail(documentId), document);
      void client.invalidateQueries({ queryKey: ["documents", "queue"] });
    },
  });
}

/** Ask for a 5-minute signed link and let the browser download the file. */
export function useDownload() {
  const api = useApi();
  return useMutation({
    mutationFn: async (versionId: string) => {
      const link = await api.send<DownloadLink>(
        "POST",
        `${BASE}/versions/${encodeURIComponent(versionId)}/download-link`,
      );
      const anchor = document.createElement("a");
      anchor.href = api.url(link.url);
      anchor.rel = "noopener noreferrer";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      return link;
    },
  });
}
