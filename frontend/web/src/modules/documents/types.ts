import type { TeamName } from "@/shared/api/types";

/** Mirrors the OpenAPI schema of /api/v1/documents (see docs/modules/document-intake.md §5). */
export type FileKind = "PDF" | "XLSX" | "XLS" | "DOCX" | "DOC" | "CSV" | "RTF" | "ZIP" | "EML" | "MSG" | "IMAGE";
export type VersionStatus =
  | "RECEIVED"
  | "SCANNING"
  | "PROCESSING"
  | "READY"
  | "NEEDS_REVIEW"
  | "UNPACKED"
  | "INFECTED"
  | "FAILED";
export type ScanStatus = "PENDING" | "CLEAN" | "INFECTED" | "ERROR";
export type TextStatus = "PENDING" | "DONE" | "NEEDS_OCR" | "NONE" | "FAILED";
export type DocumentStatus = "ACTIVE" | "ARCHIVED";
export type TypeSource = "" | "RULES" | "AI" | "USER";
export type Outcome = "ACCEPTED" | "DUPLICATE" | "REJECTED";
export type IntakeSource = "UPLOAD" | "EMAIL" | "ARCHIVE" | "API";
export type JobStage = "SCAN" | "UNPACK" | "READ" | "CLASSIFY";
export type JobStatus = "PENDING" | "RUNNING" | "DONE" | "FAILED";

export interface DocumentType {
  code: string;
  name: string;
  description: string;
  auto_detect: boolean;
}

export interface VersionRef {
  id: string;
  version_no: number;
  document_id: string;
  document_title: string;
}

export interface ClassificationCandidate {
  doc_type: string;
  score: number;
  detail: string;
  reasons: string[];
}

export interface Classification {
  rules_version?: string;
  doc_type?: string | null;
  confidence?: number;
  detail?: string;
  candidates?: ClassificationCandidate[];
}

export interface DocumentVersion {
  id: string;
  version_no: number;
  original_name: string;
  size_bytes: number;
  kind: FileKind;
  source: IntakeSource;
  parent_id: string | null;
  comment: string;
  status: VersionStatus;
  status_reason: string;
  detected_type: string;
  detected_confidence: string | null;
  classification: Classification;
  references: string[];
  possible_duplicate_of: VersionRef | null;
  scan_status: ScanStatus;
  scan_detail: string;
  text_status: TextStatus;
  page_count: number | null;
  sheet_count: number | null;
  ocr_pages: number;
  read_notes: string[];
  uploaded_by_id: string | null;
  created_at: string;
  processed_at: string | null;
}

export interface CurrentVersion {
  id: string;
  version_no: number;
  original_name: string;
  size_bytes: number;
  kind: FileKind;
  status: VersionStatus;
  status_reason: string;
  scan_status: ScanStatus;
}

export interface DocumentSummary {
  id: string;
  company_id: string;
  title: string;
  doc_type: string | null;
  doc_type_name: string | null;
  type_source: TypeSource;
  type_confidence: string | null;
  status: DocumentStatus;
  business_team: TeamName | null;
  subject_type: string;
  subject_id: string | null;
  version_count: number;
  current_version: CurrentVersion | null;
  references: string[];
  ai_generated: boolean;
  ai_confidence: string | null;
  ai_reviewed_by: string | null;
  ai_reviewed_at: string | null;
  created_at: string;
  created_by_id: string | null;
  row_version: number;
}

export interface DocumentDetail extends DocumentSummary {
  versions: DocumentVersion[];
  /** What the signed-in person may do with this document now. */
  allowed_actions: ("change" | "set_team")[];
}

export interface IntakeItem {
  id: string;
  parent_id: string | null;
  original_name: string;
  size_bytes: number;
  outcome: Outcome;
  reason_code: string;
  reason: string;
  version: {
    id: string;
    version_no: number;
    document_id: string;
    document_title: string;
    status: VersionStatus;
    status_reason: string;
    detected_type: string;
  } | null;
  duplicate_of: VersionRef | null;
}

export interface IntakeBatch {
  id: string;
  company_id: string;
  source: IntakeSource;
  mailbox: string;
  sender: string;
  subject: string;
  received_at: string;
  file_count: number;
  accepted_count: number;
  duplicate_count: number;
  rejected_count: number;
}

export interface IntakeBatchDetail extends IntakeBatch {
  items: IntakeItem[];
}

export interface DownloadLink {
  url: string;
  expires_at: string;
}

export interface TextPreview {
  pages: { no: number; method: string; text: string }[];
  sheets: { name: string; rows: string[][]; row_count: number }[];
  notes: string[];
  truncated: boolean;
}

export interface QueueJob {
  id: string;
  stage: JobStage;
  status: JobStatus;
  attempts: number;
  next_attempt_at: string;
  started_at: string | null;
  finished_at: string | null;
  last_error: string;
  version_id: string;
  version_status: VersionStatus;
  document_id: string;
  document_title: string;
  original_name: string;
  created_at: string;
}
