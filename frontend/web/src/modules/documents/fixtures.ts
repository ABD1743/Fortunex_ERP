import type { Page } from "@/shared/api/types";

import type { DocumentDetail, DocumentSummary, DocumentType, DocumentVersion, IntakeBatchDetail, QueueJob } from "./types";

export function page<T>(results: T[]): Page<T> {
  return { count: results.length, next: null, previous: null, results };
}

export const types: DocumentType[] = [
  { code: "BUYER_PO", name: "Buyer PO", description: "", auto_detect: true },
  { code: "TECH_PACK", name: "Tech pack", description: "", auto_detect: true },
  { code: "OTHER", name: "Other", description: "", auto_detect: false },
];

export const version: DocumentVersion = {
  id: "ver-1",
  version_no: 1,
  original_name: "PO 4501234567.pdf",
  size_bytes: 52_000,
  kind: "PDF",
  source: "UPLOAD",
  parent_id: null,
  comment: "From the buyer",
  status: "READY",
  status_reason: "Recognised as Buyer PO.",
  detected_type: "BUYER_PO",
  detected_confidence: "90.00",
  classification: {
    doc_type: "BUYER_PO",
    confidence: 0.9,
    candidates: [{ doc_type: "BUYER_PO", score: 0.9, detail: "", reasons: ["Purchase order title"] }],
  },
  references: ["PO:4501234567"],
  possible_duplicate_of: null,
  scan_status: "CLEAN",
  scan_detail: "No threats found",
  text_status: "DONE",
  page_count: 1,
  sheet_count: null,
  ocr_pages: 0,
  read_notes: [],
  uploaded_by_id: "u-1",
  created_at: "2026-12-01T08:00:00Z",
  processed_at: "2026-12-01T08:00:10Z",
};

export const summary: DocumentSummary = {
  id: "doc-1",
  company_id: "co-fx",
  title: "PO 4501234567",
  doc_type: "BUYER_PO",
  doc_type_name: "Buyer PO",
  type_source: "RULES",
  type_confidence: "90.00",
  status: "ACTIVE",
  business_team: { id: "team-rani", name: "Team Rani" },
  subject_type: "",
  subject_id: null,
  version_count: 1,
  current_version: {
    id: "ver-1",
    version_no: 1,
    original_name: "PO 4501234567.pdf",
    size_bytes: 52_000,
    kind: "PDF",
    status: "READY",
    status_reason: "",
    scan_status: "CLEAN",
  },
  references: ["PO:4501234567", "STYLE:FX-1001"],
  ai_generated: false,
  ai_confidence: null,
  ai_reviewed_by: null,
  ai_reviewed_at: null,
  created_at: "2026-12-01T08:00:00Z",
  created_by_id: "u-1",
  row_version: 2,
};

export const detail: DocumentDetail = { ...summary, versions: [version], allowed_actions: ["change", "set_team"] };

export const needsReview: DocumentDetail = {
  ...summary,
  doc_type: null,
  doc_type_name: null,
  type_source: "",
  type_confidence: null,
  current_version: { ...summary.current_version!, status: "NEEDS_REVIEW" },
  allowed_actions: ["change", "set_team"],
  versions: [{ ...version, status: "NEEDS_REVIEW", status_reason: "", classification: { doc_type: null, candidates: [] } }],
};

export const batch: IntakeBatchDetail = {
  id: "batch-1",
  company_id: "co-fx",
  source: "UPLOAD",
  mailbox: "",
  sender: "",
  subject: "",
  received_at: "2026-12-01T08:00:00Z",
  file_count: 2,
  accepted_count: 1,
  duplicate_count: 0,
  rejected_count: 1,
  items: [
    {
      id: "item-1",
      parent_id: null,
      original_name: "PO 4501234567.pdf",
      size_bytes: 52_000,
      outcome: "ACCEPTED",
      reason_code: "",
      reason: "",
      version: {
        id: "ver-1",
        version_no: 1,
        document_id: "doc-1",
        document_title: "PO 4501234567",
        status: "READY",
        status_reason: "Recognised as Buyer PO.",
        detected_type: "BUYER_PO",
      },
      duplicate_of: null,
    },
    {
      id: "item-2",
      parent_id: null,
      original_name: "invoice.pdf",
      size_bytes: 10,
      outcome: "REJECTED",
      reason_code: "file_content_mismatch",
      reason: "'invoice.pdf' is not really a .pdf file.",
      version: null,
      duplicate_of: null,
    },
  ],
};

export const failedJob: QueueJob = {
  id: "job-1",
  stage: "SCAN",
  status: "FAILED",
  attempts: 6,
  next_attempt_at: "2026-12-01T09:00:00Z",
  started_at: null,
  finished_at: "2026-12-01T09:00:00Z",
  last_error: "ScanUnavailable: ClamAV not reachable",
  version_id: "ver-1",
  version_status: "FAILED",
  document_id: "doc-1",
  document_title: "PO 4501234567",
  original_name: "PO 4501234567.pdf",
  created_at: "2026-12-01T08:00:00Z",
};
