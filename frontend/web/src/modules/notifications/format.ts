import type { NotificationCategory } from "./types";

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** "just now", "5 min ago", "3 h ago", "2 days ago", then the date. */
export function timeAgo(iso: string, now: Date = new Date()): string {
  const then = new Date(iso);
  const diff = now.getTime() - then.getTime();
  if (Number.isNaN(diff)) return "";
  if (diff < MINUTE) return "just now";
  if (diff < HOUR) return `${Math.floor(diff / MINUTE)} min ago`;
  if (diff < DAY) return `${Math.floor(diff / HOUR)} h ago`;
  if (diff < 7 * DAY) {
    const days = Math.floor(diff / DAY);
    return `${days} day${days === 1 ? "" : "s"} ago`;
  }
  return then.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

export const CATEGORY_LABEL: Record<NotificationCategory, string> = {
  APPROVAL: "Approvals",
  AI: "AI drafts",
  SYSTEM: "System",
};

/** Badge text: the count, capped so the bell stays small. */
export function badgeText(unread: number): string {
  return unread > 99 ? "99+" : String(unread);
}
