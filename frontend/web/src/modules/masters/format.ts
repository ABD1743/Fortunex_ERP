import type { PartyRole, PartyStatus } from "./types";

/** The four party screens: one role each, same record page. */
export interface PartyKind {
  role: PartyRole;
  path: string;
  title: string;
  singular: string;
}

export const PARTY_KINDS: PartyKind[] = [
  { role: "CUSTOMER", path: "/masters/buyers", title: "Buyers", singular: "buyer" },
  { role: "BRAND", path: "/masters/brands", title: "Brands", singular: "brand" },
  { role: "MATERIAL_SUPPLIER", path: "/masters/suppliers", title: "Suppliers", singular: "supplier" },
  { role: "FACTORY", path: "/masters/factories", title: "Factories", singular: "factory" },
];

export const ROLE_LABELS: Record<PartyRole, string> = {
  CUSTOMER: "Buyer",
  BRAND: "Brand",
  END_CUSTOMER: "End customer",
  FACTORY: "Factory",
  MATERIAL_SUPPLIER: "Supplier",
  FORWARDER: "Forwarder",
  CARRIER: "Carrier",
  CUSTOMS_BROKER: "Customs broker",
  TRUCKER: "Trucker",
  CFS: "CFS",
  BANK: "Bank",
  TEST_LAB: "Test lab",
  INSPECTION_AGENCY: "Inspection agency",
  COURIER: "Courier",
};

export const ROLES = Object.keys(ROLE_LABELS) as PartyRole[];

export const STATUS_LABELS: Record<PartyStatus, string> = {
  DRAFT: "Draft",
  PENDING_APPROVAL: "Waiting for approval",
  ACTIVE: "Active",
  ON_HOLD: "On hold",
  BLOCKED: "Blocked",
  REJECTED: "Rejected",
  MERGED: "Merged",
};

export const STATUS_COLORS: Record<PartyStatus, "default" | "info" | "success" | "warning" | "error"> = {
  DRAFT: "default",
  PENDING_APPROVAL: "info",
  ACTIVE: "success",
  ON_HOLD: "warning",
  BLOCKED: "error",
  REJECTED: "error",
  MERGED: "default",
};

export const TAX_ID_KINDS = ["BIN", "TIN", "VAT", "EIN", "TRN", "GST", "IEC"] as const;

export const ADDRESS_TYPES = ["BILLING", "SHIPPING", "FACTORY", "OFFICE", "NOTIFY", "WAREHOUSE_DC"] as const;

export const CAPABILITIES = [
  "WOVEN",
  "KNIT",
  "SWEATER",
  "DENIM",
  "OUTERWEAR",
  "SWIMWEAR",
  "INTIMATES",
  "SPORTSWEAR",
  "WORKWEAR",
  "KIDSWEAR",
  "HOME_TEXTILE",
  "ACCESSORIES",
  "PRINTING",
  "EMBROIDERY",
  "WASHING",
  "DYEING",
] as const;

export const MATERIAL_CATEGORIES = [
  "FABRIC",
  "YARN",
  "TRIMS",
  "ZIPPER",
  "LABEL",
  "THREAD",
  "PACKING",
  "ACCESSORIES",
  "CHEMICAL",
] as const;

export const CERTIFICATIONS = [
  "AMFORI_BSCI",
  "SEDEX_SMETA",
  "WRAP",
  "FCCA",
  "BETTER_WORK",
  "HIGG_FEM",
  "HIGG_FSLM",
  "OEKO_TEX",
  "GOTS",
  "OCS",
  "GRS",
  "BCI",
  "ISO_9001",
  "ISO_14001",
  "RSC",
  "NIRAPON",
  "OTHER",
] as const;

export const SEASON_TYPES = ["SPRING", "SUMMER", "FALL", "WINTER", "HOLIDAY", "BUYER_CYCLE", "YEAR"] as const;

export const RATE_TYPES = ["SPOT", "BANK_BUY", "BANK_SELL", "BUDGET"] as const;

/** "WAREHOUSE_DC" → "Warehouse dc"; "ISO_9001" → "ISO 9001". */
export function humanize(code: string): string {
  const words = code.split("_");
  return words
    .map((w, i) => (/\d/.test(w) || w.length <= 3 ? w : i === 0 ? w[0] + w.slice(1).toLowerCase() : w.toLowerCase()))
    .join(" ");
}

export function formatDate(value: string | null): string {
  if (!value) return "—";
  return new Date(value.length === 10 ? `${value}T00:00:00` : value).toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatNumber(value: number | null): string {
  return value === null ? "—" : value.toLocaleString("en-US");
}
