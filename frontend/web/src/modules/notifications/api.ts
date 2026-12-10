import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useApi } from "@/shared/api/apiContext";
import type { Page } from "@/shared/api/types";

import type { AppNotification, NotificationPreference, NotificationSummary } from "./types";

const BASE = "/api/v1/notifications";

export const notificationKeys = {
  all: ["notifications"] as const,
  summary: ["notifications", "summary"] as const,
  list: (unreadOnly: boolean, page: number) => ["notifications", "list", unreadOnly, page] as const,
  latest: ["notifications", "latest"] as const,
  preferences: ["notifications", "preferences"] as const,
};

/** Unread count for the bell; refreshed every minute and when the window regains focus. */
export function useNotificationSummary() {
  const api = useApi();
  return useQuery({
    queryKey: notificationKeys.summary,
    queryFn: ({ signal }) => api.get<NotificationSummary>(`${BASE}/summary`, { signal }),
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });
}

/** The newest notifications, for the bell panel (loaded only while it is open). */
export function useLatestNotifications(enabled: boolean) {
  const api = useApi();
  return useQuery({
    queryKey: notificationKeys.latest,
    queryFn: ({ signal }) => api.get<Page<AppNotification>>(`${BASE}/?page_size=10`, { signal }),
    enabled,
  });
}

export function useNotifications(unreadOnly: boolean, page: number) {
  const api = useApi();
  const params = new URLSearchParams({ page: String(page) });
  if (unreadOnly) params.set("unread", "true");
  return useQuery({
    queryKey: notificationKeys.list(unreadOnly, page),
    queryFn: ({ signal }) => api.get<Page<AppNotification>>(`${BASE}/?${params.toString()}`, { signal }),
    placeholderData: keepPreviousData,
  });
}

export function useMarkRead() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.send<AppNotification>("POST", `${BASE}/${encodeURIComponent(id)}/read`),
    onSuccess: () => void client.invalidateQueries({ queryKey: notificationKeys.all }),
  });
}

export function useMarkAllRead() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.send<{ updated: number }>("POST", `${BASE}/read-all`, {}),
    onSuccess: () => void client.invalidateQueries({ queryKey: notificationKeys.all }),
  });
}

export function useNotificationPreferences() {
  const api = useApi();
  return useQuery({
    queryKey: notificationKeys.preferences,
    queryFn: ({ signal }) => api.get<NotificationPreference[]>(`${BASE}/preferences`, { signal }),
  });
}

export function useSetEmailPreference() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ typeCode, email }: { typeCode: string; email: boolean }) =>
      api.send<NotificationPreference[]>("PUT", `${BASE}/preferences`, {
        preferences: [{ type_code: typeCode, email }],
      }),
    onSuccess: (preferences) => client.setQueryData(notificationKeys.preferences, preferences),
  });
}
