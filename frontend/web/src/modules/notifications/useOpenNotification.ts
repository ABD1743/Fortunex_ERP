import { useNavigate } from "react-router";

import { useMarkRead } from "./api";
import type { AppNotification } from "./types";

/** Opening a notification marks it read and goes to its record (links are always web-app paths). */
export function useOpenNotification(after?: () => void) {
  const navigate = useNavigate();
  const markRead = useMarkRead();
  return (notification: AppNotification) => {
    if (!notification.is_read) markRead.mutate(notification.id);
    after?.();
    if (notification.link.startsWith("/") && !notification.link.startsWith("//")) {
      void navigate(notification.link);
    }
  };
}
