/** Mirrors the OpenAPI schema (/api/schema/). Replaced by generated types once tools/codegen lands. */
export interface Company {
  id: string;
  code: string;
  legal_name: string;
  short_name: string;
  doc_prefix: string;
  country_code: string;
  functional_currency: string;
  fiscal_year_start_month: number;
  timezone: string;
  is_active: boolean;
}

export interface Me {
  id: string;
  /** Null for who has no mailbox of their own. */
  email: string | null;
  display_name: string;
  job_title: string;
  group_id: string;
  active_company_id: string | null;
  companies: Company[];
  /** Roles that count in the active company. */
  roles: { code: string; name: string }[];
  /** Permissions in the active company, for menus and buttons. The server checks every call. */
  permissions: string[];
  teams: Team[];
  needs_attention: Attention[];
}

/** Why a person may see nothing yet. */
export type Attention = "no_company" | "no_role" | "no_team";

export interface Team {
  id: string;
  code: string;
  name: string;
}

export interface TeamName {
  id: string;
  name: string;
}

export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}
