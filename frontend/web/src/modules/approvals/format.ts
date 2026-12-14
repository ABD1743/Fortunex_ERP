import type { ApprovalActionName, ApprovalTimelineEntry, RequestStatus, StepStatus } from "./types";

/** Reject and return must say why (server rule); the decision dialog enforces it before sending. */
export const REASON_REQUIRED: ReadonlySet<ApprovalActionName> = new Set(["reject", "return"]);
export const MAX_COMMENT = 2000;

/** Business names of the SOP document types (Order Life Cycle). Unknown codes are shown readably. */
const DOC_TYPE_LABELS: Record<string, string> = {
  SALE_ORDER: "Sale Order",
  ORDER_COSTING: "Order costing",
  BOM: "BOM",
  RMPO: "Supplier PO (RMPO)",
  FACTORY_ALLOCATION: "Factory allocation",
  SALES_CONTRACT: "Sales contract / GMPO",
  SALE_ORDER_REVISION: "Sale Order revision",
  SALES_CONTRACT_REVISION: "Sales contract revision",
  CONTAINER_COSTING: "Container costing",
  PARTY: "New party",
  PAYMENT: "Payment",
  USER_ROLE: "Role for a person",
};

export function docTypeLabel(code: string): string {
  return DOC_TYPE_LABELS[code] ?? humanize(code);
}

export function humanize(code: string): string {
  const text = code.replaceAll("_", " ").toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export type ChipColor = "default" | "primary" | "success" | "error" | "warning" | "info";

export function statusColor(status: RequestStatus | StepStatus): ChipColor {
  switch (status) {
    case "APPROVED":
      return "success";
    case "REJECTED":
      return "error";
    case "RETURNED":
      return "warning";
    case "PENDING":
      return "primary";
    default:
      return "default";
  }
}

export type DeadlineState = "on_track" | "due_soon" | "overdue" | "escalated";

const DUE_SOON_MS = 4 * 60 * 60 * 1000;

/** How urgent a pending step is: escalated beats overdue beats due within 4 hours. */
export function deadlineState(dueAt: string | null, isEscalated: boolean, now: Date = new Date()): DeadlineState {
  if (isEscalated) return "escalated";
  if (!dueAt) return "on_track";
  const remaining = new Date(dueAt).getTime() - now.getTime();
  if (remaining <= 0) return "overdue";
  if (remaining <= DUE_SOON_MS) return "due_soon";
  return "on_track";
}

export const DEADLINE_LABEL: Record<DeadlineState, string> = {
  on_track: "On time",
  due_soon: "Due soon",
  overdue: "Overdue",
  escalated: "Escalated",
};

export const DEADLINE_COLOR: Record<DeadlineState, ChipColor> = {
  on_track: "default",
  due_soon: "warning",
  overdue: "error",
  escalated: "error",
};

const dateTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export function formatDateTime(iso: string | null | undefined, timeZone?: string): string {
  if (!iso) return "—";
  const value = new Date(iso);
  if (Number.isNaN(value.getTime())) return "—";
  if (!timeZone) return dateTime.format(value);
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short", timeZone }).format(value);
}

export const ACTION_LABEL: Record<ApprovalTimelineEntry["action"], string> = {
  SUBMITTED: "Submitted",
  APPROVED: "Approved",
  REJECTED: "Rejected",
  RETURNED: "Returned for correction",
  CANCELLED: "Withdrawn",
  REMINDED: "Reminder sent",
  ESCALATED: "Escalated",
  ESCALATION_FAILED: "Escalation failed",
  APPROVERS_CHANGED: "Approvers changed",
};
