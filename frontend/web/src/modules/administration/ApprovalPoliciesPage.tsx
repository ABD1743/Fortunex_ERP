import { Alert, Chip, Paper, Skeleton, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from "@mui/material";

import { useApprovalPolicies } from "@/modules/approvals/api";
import { docTypeLabel, humanize } from "@/modules/approvals/format";
import type { ApprovalPolicy, ApprovalPolicyStep } from "@/modules/approvals/types";
import { ProblemAlert } from "@/shared/components/ProblemAlert";

function dueText(days: number): string {
  return days === 0 ? "Same day" : `${days} business day${days === 1 ? "" : "s"}`;
}

function approver(step: ApprovalPolicyStep): string {
  if (step.approver_type === "USER") return "Named user";
  const roles = step.approver_roles.map(humanize).join(" / ");
  return step.approver_scope === "BUSINESS_TEAM" ? `${roles} of the team` : roles;
}

function escalation(step: ApprovalPolicyStep): string {
  if (step.escalate_to_roles.length === 0 && !step.escalate_to_user_id) return "—";
  const target = step.escalate_to_roles.length ? step.escalate_to_roles.map(humanize).join(" / ") : "Named user";
  return `${target} after ${step.escalate_after_business_days} business day${step.escalate_after_business_days === 1 ? "" : "s"}`;
}

function conditionText(policy: ApprovalPolicy): string {
  const entries = Object.entries(policy.condition);
  if (entries.length === 0) return "Always";
  return entries.map(([k, v]) => `${humanize(k)} = ${Array.isArray(v) ? v.join(" or ") : String(v)}`).join(", ");
}

/** SOP approval policies (ERP Entry SOP). Changing them needs the "approvals.manage_policies" permission. */
export function ApprovalPoliciesPage() {
  const query = useApprovalPolicies();

  return (
    <Stack spacing={2}>
      <Typography variant="h1">Approval policies</Typography>
      <Alert severity="info">
        Who approves each document and by when, following the ERP Entry SOP. Every approval is due on its day; if it is still
        pending the next business day it escalates. Documents already waiting keep the steps they were submitted with.
      </Alert>
      <ProblemAlert error={query.error} />
      {query.isLoading && <Skeleton variant="rounded" height={200} />}
      {query.data && (
        <TableContainer component={Paper}>
          <Table size="small" aria-label="Approval policies">
            <TableHead>
              <TableRow>
                <TableCell>Document</TableCell>
                <TableCell>Applies when</TableCell>
                <TableCell>Step</TableCell>
                <TableCell>Approver</TableCell>
                <TableCell>Due</TableCell>
                <TableCell>Escalates to</TableCell>
                <TableCell>Status</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {query.data.results.flatMap((policy) =>
                policy.steps.map((step, index) => (
                  <TableRow key={`${policy.id}-${step.step_no}`} hover>
                    {index === 0 && (
                      <>
                        <TableCell rowSpan={policy.steps.length} sx={{ verticalAlign: "top" }}>
                          <Typography fontWeight={600}>{docTypeLabel(policy.doc_type)}</Typography>
                          <Typography variant="body2" color="text.secondary">
                            {policy.code}
                          </Typography>
                        </TableCell>
                        <TableCell rowSpan={policy.steps.length} sx={{ verticalAlign: "top" }}>
                          {conditionText(policy)}
                        </TableCell>
                      </>
                    )}
                    <TableCell>
                      {step.step_no}. {step.name}
                    </TableCell>
                    <TableCell>{approver(step)}</TableCell>
                    <TableCell>{dueText(step.due_business_days)}</TableCell>
                    <TableCell>{escalation(step)}</TableCell>
                    {index === 0 && (
                      <TableCell rowSpan={policy.steps.length} sx={{ verticalAlign: "top" }}>
                        <Chip size="small" label={policy.is_active ? "Active" : "Inactive"} color={policy.is_active ? "success" : "default"} />
                      </TableCell>
                    )}
                  </TableRow>
                )),
              )}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Stack>
  );
}
