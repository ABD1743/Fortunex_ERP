import type { Band, DraftStatus, Engine, FieldValue, Locator, RunStatus } from "./types";

type ChipColor = "default" | "primary" | "success" | "warning" | "error" | "info";

export const BAND_LABELS: Record<Band, string> = { GREEN: "High", AMBER: "Check", RED: "Low" };
export const BAND_COLORS: Record<Band, ChipColor> = { GREEN: "success", AMBER: "warning", RED: "error" };

export function bandOf(confidence: number, green: number, amber: number): Band {
  if (confidence >= green) return "GREEN";
  if (confidence >= amber) return "AMBER";
  return "RED";
}

export const DRAFT_STATUS_LABELS: Record<DraftStatus, string> = {
  READY_FOR_REVIEW: "To review",
  PENDING_APPROVAL: "Waiting for approval",
  SAVED: "Saved to ERP",
  REJECTED: "Rejected",
  SUPERSEDED: "Superseded",
};

export const DRAFT_STATUS_COLORS: Record<DraftStatus, ChipColor> = {
  READY_FOR_REVIEW: "primary",
  PENDING_APPROVAL: "info",
  SAVED: "success",
  REJECTED: "default",
  SUPERSEDED: "default",
};

export const RUN_STATUS_LABELS: Record<RunStatus, string> = {
  QUEUED: "Queued",
  RUNNING: "Reading",
  DONE: "Done",
  NO_READER: "Needs a person",
  SKIPPED: "Skipped",
  FAILED: "Failed",
};

export const RUN_STATUS_COLORS: Record<RunStatus, ChipColor> = {
  QUEUED: "default",
  RUNNING: "info",
  DONE: "success",
  NO_READER: "warning",
  SKIPPED: "default",
  FAILED: "error",
};

export function engineLabel(engine: Engine, reader: string): string {
  if (engine === "FIXED_READER") return `Layout reader${reader ? ` (${reader.replace(/_/g, " ")})` : ""}`;
  if (engine === "AI_MODEL") return "AI model";
  return "—";
}

const ACRONYMS = new Set(["PO", "PI", "LC", "BL", "AWB", "QC", "UPC"]);

export function docTypeLabel(code: string): string {
  if (!code) return "—";
  return code
    .split("_")
    .map((w) => (ACRONYMS.has(w) ? w : w.charAt(0) + w.slice(1).toLowerCase()))
    .join(" ");
}

const NUMBER = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 4 });
const MONEY = new Intl.NumberFormat("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function formatNumber(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : NUMBER.format(value);
}

export function formatMoney(value: number | null | undefined, currency = ""): string {
  if (value === null || value === undefined) return "—";
  return `${currency ? `${currency} ` : ""}${MONEY.format(value)}`;
}

export function formatValue(value: FieldValue | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") return NUMBER.format(value);
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return value;
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  return new Date(value).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
}

export function locatorLabel(locator: Locator | null): string {
  if (!locator) return "Not found in the document";
  if (locator.sheet) return `Sheet ${locator.sheet}, row ${locator.row}, column ${locator.col}`;
  return `Page ${locator.page}`;
}

/** Fields whose values are numbers (everything else is text, dates as YYYY-MM-DD). */
const NUMERIC = /(^|\.)(sizes\.[^.]+|unit_price|amount|pack_size|cartons|carton_price|quantity|total_\w+|printed_\w+)$/;

export function isNumericPath(path: string): boolean {
  return NUMERIC.test(path);
}

/** Turn what a reviewer typed into the value sent to the API; ``undefined`` when it is not valid. */
export function parseInput(path: string, text: string): FieldValue | undefined {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  if (!isNumericPath(path)) return trimmed;
  const value = Number(trimmed.replace(/,/g, ""));
  return Number.isFinite(value) && value >= 0 ? value : undefined;
}

export function confidenceText(confidence: number): string {
  return `${Math.round(confidence)}%`;
}

const LETTER_SIZE = /^(\d?)(X*)(S|M|L)$/;
const PLUS_SIZE = /^(\d)X$/;
const bySize = new Intl.Collator("en", { numeric: true }).compare;

/** Place of a letter size: … XXS, XS, S, M, L, XL, 2XL, 3XL …; undefined for any other size. */
function letterRank(size: string): number | undefined {
  const text = size.trim().toUpperCase();
  const plus = PLUS_SIZE.exec(text);
  if (plus) return 2 + Number(plus[1]);
  const letter = LETTER_SIZE.exec(text);
  if (!letter) return undefined;
  const [, digits = "", xs = "", base] = letter;
  if (base === "M") return digits || xs ? undefined : 1;
  if (digits && !xs) return undefined;
  const steps = digits ? Number(digits) : xs.length;
  return base === "S" ? -steps : 2 + steps;
}

/**
 * Every size on the order, smallest first as garment people read them: numbers (28, 30, 30/32), then
 * letters (S, M, L, XL). Neither PostgreSQL jsonb nor JavaScript keeps the order of the document.
 */
export function sizesOf(lines: { sizes?: Record<string, number> }[]): string[] {
  const sizes = [...new Set(lines.flatMap((line) => Object.keys(line.sizes ?? {})))];
  return sizes.sort((a, b) => {
    const [left, right] = [letterRank(a), letterRank(b)];
    if (left !== undefined && right !== undefined) return left - right || bySize(a, b);
    if (left !== undefined) return 1;
    return right !== undefined ? -1 : bySize(a, b);
  });
}

/** "S=10, M=20" → {S: 10, M: 20}; ``undefined`` when it cannot be read. */
export function parseSizes(text: string): Record<string, number> | undefined {
  const out: Record<string, number> = {};
  for (const part of text.split(",")) {
    const [size = "", qty = "", ...rest] = part.split("=").map((p) => p.trim());
    const value = Number(qty);
    if (!size || size.includes(".") || rest.length > 0 || !Number.isFinite(value) || value <= 0) return undefined;
    out[size] = value;
  }
  return out;
}
