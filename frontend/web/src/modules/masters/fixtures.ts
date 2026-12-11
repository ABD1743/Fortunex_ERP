import type { Page } from "@/shared/api/types";

import type { Country, Currency, PartyDetail, PartySummary, Season } from "./types";

export function page<T>(results: T[]): Page<T> {
  return { count: results.length, next: null, previous: null, results };
}

export const countries: Country[] = [
  { code: "BD", name: "Bangladesh" },
  { code: "US", name: "United States" },
];

export const currencies: Currency[] = [
  { code: "BDT", name: "Bangladeshi taka", symbol: "৳", minor_units: 2, is_active: true, row_version: 1 },
  { code: "JPY", name: "Japanese yen", symbol: "¥", minor_units: 0, is_active: false, row_version: 1 },
  { code: "USD", name: "US dollar", symbol: "$", minor_units: 2, is_active: true, row_version: 1 },
];

export const walmart: PartySummary = {
  id: "p-wal",
  code: "WAL",
  name: "Walmart Inc.",
  short_name: "Walmart",
  country_code: "US",
  country_name: "United States",
  roles: ["CUSTOMER", "END_CUSTOMER"],
  status: "ACTIVE",
  is_related_party: false,
  ai_generated: false,
  updated_at: "2026-12-01T08:00:00Z",
};

export const factory: PartyDetail = {
  id: "p-ssl",
  code: "SSL",
  name: "Square Sweaters Ltd",
  short_name: "",
  roles: ["FACTORY"],
  business_scope: "DOMESTIC",
  country_code: "BD",
  country_name: "Bangladesh",
  tax_ids: { BIN: "000111222" },
  default_currency: "USD",
  parent_party: null,
  is_related_party: false,
  website: "",
  notes: "",
  status: "DRAFT",
  status_reason: "",
  merged_into: null,
  approved_by_name: null,
  approved_at: null,
  ai_generated: true,
  ai_confidence: "86.00",
  ai_reviewed_at: null,
  companies: [],
  addresses: [
    {
      id: "a-1",
      address_type: "FACTORY",
      label: "",
      line1: "Plot 12, BSCIC",
      line2: "",
      city: "Gazipur",
      state: "",
      postal_code: "1700",
      country_code: "BD",
      is_default: true,
      row_version: 1,
    },
  ],
  contacts: [],
  certifications: [
    {
      id: "c-1",
      cert_type: "WRAP",
      certificate_no: "W-1",
      issued_by: "WRAP",
      valid_from: "2024-01-01",
      valid_until: "2025-01-01",
      row_version: 1,
    },
  ],
  factory_profile: {
    capabilities: ["SWEATER", "KNIT"],
    monthly_capacity_pcs: 250000,
    sewing_lines: 40,
    employee_count: null,
    notes: "",
    row_version: 1,
  },
  supplier_profile: null,
  brands: [],
  created_at: "2026-12-01T08:00:00Z",
  updated_at: "2026-12-01T08:00:00Z",
  row_version: 3,
};

export const season: Season = {
  id: "s-1",
  code: "C3A-25",
  name: "Catalyst cycle 3A",
  season_type: "BUYER_CYCLE",
  year: 2025,
  buyer: { id: "p-cat", code: "CAT", name: "Catalyst Brands", status: "ACTIVE" },
  start_date: null,
  end_date: null,
  sequence: 3,
  is_active: true,
  row_version: 1,
};
