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
  email: string;
  display_name: string;
  job_title: string;
  group_id: string;
  active_company_id: string | null;
  companies: Company[];
}

export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}
