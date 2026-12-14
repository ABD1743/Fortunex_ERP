import type { TeamName } from "@/shared/api/types";

/** AI Platform Core API shapes (backend fortunex/platform/ai/api/serializers.py). */

export type Band = "GREEN" | "AMBER" | "RED";
export type DraftStatus = "READY_FOR_REVIEW" | "PENDING_APPROVAL" | "SAVED" | "REJECTED" | "SUPERSEDED";
export type RunStatus = "QUEUED" | "RUNNING" | "DONE" | "NO_READER" | "SKIPPED" | "FAILED";
export type Engine = "FIXED_READER" | "AI_MODEL" | "";
export type Level = "L0" | "L2";

export interface AiStatus {
  provider: string;
  model: string;
  enabled: boolean;
  available: boolean;
  budget_usd: string;
  spent_usd: string;
}

export interface ReaderCheck {
  severity: "ERROR" | "WARNING";
  code: string;
  message: string;
  path: string;
}

export interface ValidationIssue {
  path: string;
  code: string;
  message: string;
}

export interface RuleResult {
  code: string;
  outcome: "PASS" | "WARNING" | "ERROR";
  message: string;
  paths: string[];
  description: string;
}

export interface MatchCandidate {
  id: string;
  code: string;
  label: string;
  score: number;
}

export interface FieldMatch {
  kind: string;
  score: number;
  id: string | null;
  code: string;
  label: string;
  candidates: MatchCandidate[];
}

export interface Locator {
  page?: number;
  sheet?: string;
  row?: number;
  col?: number;
}

export type FieldValue = string | number | boolean | null;

export interface DraftField {
  path: string;
  label: string;
  position: number;
  required: boolean;
  extracted_value: FieldValue;
  value: FieldValue;
  support: number;
  match_score: number | null;
  rule_cap: number;
  confidence: number;
  locator: Locator | null;
  corrected: boolean;
  corrected_by: { id: string; name: string } | null;
  corrected_at: string | null;
}

export interface ExtractionRun {
  id: string;
  document_id: string;
  version_id: string;
  document_title: string;
  file_name: string;
  version_no: number;
  trigger: "INTAKE" | "USER";
  status: RunStatus;
  attempts: number;
  doc_type: string;
  type_source: string;
  classification_confidence: string;
  classification: Record<string, unknown>;
  engine: Engine;
  reader: string;
  buyer_format: string;
  schema_name: string;
  model: string;
  checks: ReaderCheck[];
  record_count: number;
  draft_count: number;
  error_code: string;
  error_message: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface DraftSummary {
  id: string;
  run_id: string;
  document_id: string;
  version_id: string;
  record_no: number;
  doc_type: string;
  reference: string;
  title: string;
  file_name: string;
  buyer_name: string;
  business_team: TeamName | null;
  total_quantity: number | null;
  total_amount: number | null;
  currency: string;
  engine: Engine;
  reader: string;
  confidence: string;
  band: Band;
  blocking: boolean;
  status: DraftStatus;
  status_reason: string;
  correction_count: number;
  created_at: string;
  row_version: number;
}

export interface OrderLine {
  key: string;
  style?: string;
  color_name?: string;
  color_code?: string;
  description?: string;
  sizes?: Record<string, number>;
  unit_price?: number | null;
  pack_size?: number | null;
  cartons?: number | null;
  carton_price?: number | null;
  quantity?: number;
  amount?: number | null;
}

export interface DraftDetail extends DraftSummary {
  /** The person may correct, submit and reject this draft; others who see it only read it. */
  can_review: boolean;
  schema_name: string;
  payload: Record<string, unknown> & { lines?: OrderLine[] };
  extracted_payload: Record<string, unknown>;
  reader_checks: ReaderCheck[];
  validation_issues: ValidationIssue[];
  rule_results: RuleResult[];
  matches: Record<string, FieldMatch>;
  classification_confidence: string;
  reviewed_by: { id: string; name: string } | null;
  reviewed_at: string | null;
  submitted_by: { id: string; name: string } | null;
  submitted_at: string | null;
  approval_request_id: string | null;
  decided_at: string | null;
  target_subject_type: string;
  saved_subject_id: string | null;
  saved_ref: string;
  saved_path: string;
  green_threshold: number;
  amber_threshold: number;
  target: { subject_type: string; label: string } | null;
  run: ExtractionRun;
  fields: DraftField[];
}

export type ChangeOp = "replace" | "confirm" | "add_line" | "remove_line";

export interface DraftChange {
  op: ChangeOp;
  path?: string;
  value?: unknown;
}

export interface CompanySetting {
  ai_enabled: boolean;
  monthly_budget_usd: string | null;
  row_version: number | null;
  updated_at: string | null;
}

export interface AutomationPolicy {
  doc_type: string;
  level: Level;
  green_threshold: number;
  amber_threshold: number;
  note: string;
  has_extractor: boolean;
  has_target: boolean;
}

export interface BusinessRule {
  subject: string;
  code: string;
  severity: "ERROR" | "WARNING";
  description: string;
  locked: boolean;
  default_params: Record<string, unknown>;
  enabled: boolean;
  params: Record<string, unknown>;
  note: string;
}
