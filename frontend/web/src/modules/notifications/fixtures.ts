import type { AppNotification, NotificationPreference } from "./types";

export const unread: AppNotification = {
  id: "n-1",
  type_code: "approvals.step_waiting",
  category: "APPROVAL",
  title: "Approval needed: Order costing CST-0001",
  body: "BH / MM approval is waiting for your decision. Due 10 Dec 2026 18:00.",
  link: "/approvals/req-1",
  company_id: "co-fx",
  subject_type: "core.approval_request",
  subject_id: "req-1",
  created_at: new Date(Date.now() - 5 * 60_000).toISOString(),
  read_at: null,
  is_read: false,
};

export const read: AppNotification = {
  ...unread,
  id: "n-2",
  type_code: "approvals.completed",
  title: "Order costing CST-0000 approved",
  body: "Your order costing CST-0000 was approved by Management.",
  link: "/approvals/req-0",
  read_at: "2026-12-09T10:00:00Z",
  is_read: true,
};

export const page = <T,>(results: T[]) => ({ count: results.length, next: null, previous: null, results });

export const preferences: NotificationPreference[] = [
  {
    type_code: "approvals.step_waiting",
    category: "APPROVAL",
    type_label: "Approval waiting for me",
    description: "A document needs your approval.",
    email: true,
    email_mandatory: false,
  },
  {
    type_code: "approvals.escalated",
    category: "APPROVAL",
    type_label: "Approval escalated to me",
    description: "An approval was not decided in time and was escalated to you.",
    email: true,
    email_mandatory: true,
  },
];
