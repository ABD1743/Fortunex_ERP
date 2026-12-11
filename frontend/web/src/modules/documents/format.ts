import type { Outcome, VersionStatus } from "./types";

export type ChipColor = "default" | "primary" | "success" | "error" | "warning" | "info";

/** Accepted on the upload page and by the server (docs/modules/document-intake.md §3). */
export const ACCEPT =
  ".pdf,.xlsx,.xlsm,.xls,.docx,.doc,.csv,.rtf,.zip,.eml,.msg,.jpg,.jpeg,.png,.tif,.tiff,.bmp,.heic,.heif";
export const ALLOWED_EXTENSIONS = new Set(ACCEPT.split(","));
export const MAX_FILES = 20;
export const MAX_FILE_BYTES = 100 * 1024 * 1024;
/** All files of one upload together (server DOCUMENT_MAX_REQUEST_MB). */
export const MAX_UPLOAD_BYTES = 250 * 1024 * 1024;

export function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot).toLowerCase() : "";
}

/** Checks the browser can make before sending; the server repeats them and checks the content. */
export function precheck(file: File): string | null {
  if (!ALLOWED_EXTENSIONS.has(extensionOf(file.name))) return "This file type is not accepted.";
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_FILE_BYTES) return "The file is larger than 100 MB.";
  return null;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatDateTime(value: string | null): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

const STATUS_LABELS: Record<VersionStatus, string> = {
  RECEIVED: "Received",
  SCANNING: "Scanning",
  PROCESSING: "Processing",
  READY: "Ready",
  NEEDS_REVIEW: "Needs review",
  UNPACKED: "Unpacked",
  INFECTED: "Malware found",
  FAILED: "Failed",
};

export function statusLabel(status: VersionStatus): string {
  return STATUS_LABELS[status] ?? status;
}

export function statusColor(status: VersionStatus): ChipColor {
  switch (status) {
    case "READY":
    case "UNPACKED":
      return "success";
    case "NEEDS_REVIEW":
      return "warning";
    case "INFECTED":
    case "FAILED":
      return "error";
    default:
      return "info";
  }
}

/** Processing is still going on: the page polls until it settles. */
export function isInProgress(status: VersionStatus | undefined): boolean {
  return status === "RECEIVED" || status === "SCANNING" || status === "PROCESSING";
}

export function outcomeColor(outcome: Outcome): ChipColor {
  return outcome === "ACCEPTED" ? "success" : outcome === "DUPLICATE" ? "warning" : "error";
}

export function outcomeLabel(outcome: Outcome): string {
  return outcome === "ACCEPTED" ? "Accepted" : outcome === "DUPLICATE" ? "Already received" : "Refused";
}

/** "PO:4501234567" → "PO 4501234567" */
export function referenceLabel(reference: string): string {
  const [kind, value] = reference.split(":", 2);
  return value ? `${kind} ${value}` : reference;
}

export function percent(confidence: string | number | null | undefined): string {
  if (confidence === null || confidence === undefined || confidence === "") return "—";
  return `${Math.round(Number(confidence))}%`;
}
