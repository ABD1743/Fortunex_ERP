/** Mirrors the master data API (/api/v1/masters). Replaced by generated types once tools/codegen lands. */
export type PartyRole =
  | "CUSTOMER"
  | "BRAND"
  | "END_CUSTOMER"
  | "FACTORY"
  | "MATERIAL_SUPPLIER"
  | "FORWARDER"
  | "CARRIER"
  | "CUSTOMS_BROKER"
  | "TRUCKER"
  | "CFS"
  | "BANK"
  | "TEST_LAB"
  | "INSPECTION_AGENCY"
  | "COURIER";

export type PartyStatus = "DRAFT" | "PENDING_APPROVAL" | "ACTIVE" | "ON_HOLD" | "BLOCKED" | "REJECTED" | "MERGED";

export interface PartySummary {
  id: string;
  code: string;
  name: string;
  short_name: string;
  country_code: string;
  country_name: string;
  roles: PartyRole[];
  status: PartyStatus;
  is_related_party: boolean;
  ai_generated: boolean;
  updated_at: string;
}

export interface PartyRef {
  id: string;
  code: string;
  name: string;
  status: PartyStatus;
}

export interface Address {
  id: string;
  address_type: string;
  label: string;
  line1: string;
  line2: string;
  city: string;
  state: string;
  postal_code: string;
  country_code: string;
  is_default: boolean;
  row_version: number;
}

export interface Contact {
  id: string;
  name: string;
  job_title: string;
  email: string;
  phone: string;
  receives_documents: boolean;
  is_primary: boolean;
  row_version: number;
}

export interface Certification {
  id: string;
  cert_type: string;
  certificate_no: string;
  issued_by: string;
  valid_from: string | null;
  valid_until: string | null;
  row_version: number;
}

export interface FactoryProfile {
  capabilities: string[];
  monthly_capacity_pcs: number | null;
  sewing_lines: number | null;
  employee_count: number | null;
  notes: string;
  row_version: number;
}

export interface SupplierProfile {
  material_categories: string[];
  lead_time_days: number | null;
  minimum_order: string;
  notes: string;
  row_version: number;
}

export interface PartyDetail {
  id: string;
  code: string;
  name: string;
  short_name: string;
  roles: PartyRole[];
  business_scope: "INTERNATIONAL" | "DOMESTIC";
  country_code: string;
  country_name: string;
  tax_ids: Record<string, string>;
  default_currency: string | null;
  parent_party: PartyRef | null;
  is_related_party: boolean;
  website: string;
  notes: string;
  status: PartyStatus;
  status_reason: string;
  merged_into: PartyRef | null;
  approved_by_name: string | null;
  approved_at: string | null;
  ai_generated: boolean;
  ai_confidence: string | null;
  ai_reviewed_at: string | null;
  companies: { id: string; code: string; name: string }[];
  addresses: Address[];
  contacts: Contact[];
  certifications: Certification[];
  factory_profile: FactoryProfile | null;
  supplier_profile: SupplierProfile | null;
  brands: PartyRef[];
  created_at: string;
  updated_at: string;
  row_version: number;
}

export interface SimilarParty {
  id: string;
  code: string;
  name: string;
  status: PartyStatus;
  reason: "NAME" | "SIMILAR_NAME" | "TAX_ID";
  score: number;
}

export interface Country {
  code: string;
  name: string;
}

export interface Currency {
  code: string;
  name: string;
  symbol: string;
  minor_units: number;
  is_active: boolean;
  row_version: number;
}

export interface ExchangeRate {
  id: string;
  from_currency: string;
  to_currency: string;
  rate_date: string;
  rate_type: "SPOT" | "BANK_BUY" | "BANK_SELL" | "BUDGET";
  rate: string;
  source: string;
  created_at: string;
}

export type SeasonType = "SPRING" | "SUMMER" | "FALL" | "WINTER" | "HOLIDAY" | "BUYER_CYCLE" | "YEAR";

export interface Season {
  id: string;
  code: string;
  name: string;
  season_type: SeasonType;
  year: number;
  buyer: PartyRef | null;
  start_date: string | null;
  end_date: string | null;
  sequence: number;
  is_active: boolean;
  row_version: number;
}
