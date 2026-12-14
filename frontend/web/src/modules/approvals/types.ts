/** Approval engine API shapes (mirror /api/schema/, tag "approvals"). */
export type RequestStatus = "PENDING" | "APPROVED" | "REJECTED" | "RETURNED" | "CANCELLED";
export type StepStatus = "WAITING" | "PENDING" | "APPROVED" | "REJECTED" | "RETURNED" | "CANCELLED";
export type ApprovalActionName = "approve" | "reject" | "return" | "withdraw";
export type ApprovalBox = "submitted" | "handled" | "all";

export interface UserRef {
  id: string;
  display_name: string;
}

export interface CurrentStep {
  step_no: number;
  name: string;
  due_at: string | null;
  is_overdue: boolean;
  is_escalated: boolean;
}

export interface ApprovalRequestSummary {
  id: string;
  company_id: string;
  company_code: string;
  doc_type: string;
  policy_code: string;
  subject_type: string;
  subject_id: string;
  subject_ref: string;
  subject_title: string;
  subject_path: string;
  status: RequestStatus;
  current_step_no: number;
  current_step: CurrentStep | null;
  requested_by: UserRef | null;
  requested_at: string;
  completed_at: string | null;
  row_version: number;
}

export interface ApprovalStepApprover {
  user: UserRef | null;
  source: "ASSIGNED" | "ESCALATION" | "DELEGATION";
  /** The approver this person stands in for. */
  on_behalf_of: UserRef | null;
  created_at: string;
}

export interface ApprovalStep {
  id: string;
  step_no: number;
  name: string;
  status: StepStatus;
  approver_type: "ROLE" | "USER";
  approver_roles: string[];
  approver_scope: string;
  due_business_days: number;
  activated_at: string | null;
  due_at: string | null;
  escalate_at: string | null;
  reminded_at: string | null;
  escalated_at: string | null;
  decided_by: UserRef | null;
  decided_at: string | null;
  decision_comment: string;
  approvers: ApprovalStepApprover[];
}

export interface ApprovalTimelineEntry {
  id: string;
  action: "SUBMITTED" | "APPROVED" | "REJECTED" | "RETURNED" | "CANCELLED" | "REMINDED" | "ESCALATED" | "ESCALATION_FAILED" | "APPROVERS_CHANGED";
  actor: UserRef | null;
  on_behalf_of: UserRef | null;
  step_no: number | null;
  comment: string;
  occurred_at: string;
}

export interface ApprovalRequestDetail extends ApprovalRequestSummary {
  attributes: Record<string, string | number | boolean | null>;
  time_zone: string;
  steps: ApprovalStep[];
  actions: ApprovalTimelineEntry[];
  available_actions: ApprovalActionName[];
}

export interface InboxItem {
  step_id: string;
  step_no: number;
  name: string;
  due_at: string | null;
  escalate_at: string | null;
  is_overdue: boolean;
  is_escalated: boolean;
  /** Name of the approver I stand in for; null when I approve in my own right. */
  on_behalf_of: string | null;
  request: ApprovalRequestSummary;
}

export interface ApprovalPolicyStep {
  step_no: number;
  name: string;
  approver_type: "ROLE" | "USER";
  approver_roles: string[];
  approver_scope: string;
  approver_user_id: string | null;
  due_business_days: number;
  escalate_to_roles: string[];
  escalate_to_user_id: string | null;
  escalate_scope: string;
  escalate_after_business_days: number;
}

export interface ApprovalPolicy {
  id: string;
  code: string;
  name: string;
  doc_type: string;
  condition: Record<string, unknown>;
  priority: number;
  calendar_location_id: string | null;
  require_distinct_approvers: boolean;
  description: string;
  is_active: boolean;
  steps: ApprovalPolicyStep[];
  row_version: number;
  updated_at: string;
}
