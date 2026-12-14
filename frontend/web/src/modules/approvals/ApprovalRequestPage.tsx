import CheckOutlined from "@mui/icons-material/CheckOutlined";
import CloseOutlined from "@mui/icons-material/CloseOutlined";
import OpenInNewOutlined from "@mui/icons-material/OpenInNewOutlined";
import UndoOutlined from "@mui/icons-material/UndoOutlined";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Divider,
  List,
  ListItem,
  ListItemText,
  Skeleton,
  Stack,
  Step,
  StepContent,
  StepLabel,
  Stepper,
  Typography,
} from "@mui/material";
import { useState } from "react";
import { Link as RouterLink, useParams } from "react-router";

import { ApiProblem } from "@/shared/api/problem";
import { ProblemAlert } from "@/shared/components/ProblemAlert";

import { useApprovalDecision, useApprovalRequest } from "./api";
import { DecisionDialog } from "./components/DecisionDialog";
import { DeadlineChip } from "./components/DeadlineChip";
import { StatusChip } from "./components/StatusChip";
import { ACTION_LABEL, docTypeLabel, formatDateTime, humanize } from "./format";
import type { ApprovalActionName, ApprovalRequestDetail, ApprovalStep } from "./types";

const BUTTONS: { action: ApprovalActionName; label: string; icon: React.ReactElement; variant: "contained" | "outlined" }[] = [
  { action: "approve", label: "Approve", icon: <CheckOutlined fontSize="small" />, variant: "contained" },
  { action: "reject", label: "Reject", icon: <CloseOutlined fontSize="small" />, variant: "outlined" },
  { action: "return", label: "Return for correction", icon: <UndoOutlined fontSize="small" />, variant: "outlined" },
  { action: "withdraw", label: "Withdraw", icon: <UndoOutlined fontSize="small" />, variant: "outlined" },
];

function approverText(step: ApprovalStep): string {
  if (step.approvers.length > 0) {
    return step.approvers
      .map((a) => {
        const name = a.user?.display_name ?? "—";
        if (a.on_behalf_of) return `${name} (for ${a.on_behalf_of.display_name})`;
        return a.source === "ESCALATION" ? `${name} (escalation)` : name;
      })
      .join(", ");
  }
  return step.approver_type === "ROLE" ? step.approver_roles.map(humanize).join(" / ") : "Named approver";
}

/** "Amit" or, when he stood in, "Amit for Rani". */
function deciderText(step: ApprovalStep): string {
  const decider = step.decided_by;
  const standsFor = step.approvers.find((a) => a.user?.id === decider?.id)?.on_behalf_of;
  return standsFor ? `${decider?.display_name} for ${standsFor.display_name}` : (decider?.display_name ?? "");
}

function StepsCard({ request }: { request: ApprovalRequestDetail }) {
  const active = request.steps.findIndex((s) => s.status === "PENDING");
  return (
    <Card>
      <CardContent>
        <Typography variant="h3" gutterBottom>
          Approval steps
        </Typography>
        <Stepper orientation="vertical" activeStep={active === -1 ? request.steps.length : active}>
          {request.steps.map((step) => (
            <Step key={step.id} completed={step.status === "APPROVED"} expanded>
              <StepLabel error={step.status === "REJECTED"} optional={<StatusChip status={step.status} />}>
                {step.name}
              </StepLabel>
              <StepContent>
                <Typography variant="body2" color="text.secondary">
                  Approver: {approverText(step)}
                </Typography>
                {step.status === "PENDING" && (
                  <Stack direction="row" spacing={1} alignItems="center" sx={{ mt: 0.5 }}>
                    <Typography variant="body2">Due {formatDateTime(step.due_at, request.time_zone)}</Typography>
                    <DeadlineChip dueAt={step.due_at} isEscalated={step.escalated_at !== null} />
                  </Stack>
                )}
                {step.decided_by && (
                  <Typography variant="body2" sx={{ mt: 0.5 }}>
                    {humanize(step.status)} by {deciderText(step)}, {formatDateTime(step.decided_at)}
                    {step.decision_comment && ` — “${step.decision_comment}”`}
                  </Typography>
                )}
              </StepContent>
            </Step>
          ))}
        </Stepper>
      </CardContent>
    </Card>
  );
}

function TimelineCard({ request }: { request: ApprovalRequestDetail }) {
  return (
    <Card>
      <CardContent>
        <Typography variant="h3" gutterBottom>
          History
        </Typography>
        <List dense disablePadding>
          {request.actions.map((entry, index) => (
            <Box key={entry.id}>
              {index > 0 && <Divider component="li" />}
              <ListItem disableGutters>
                <ListItemText
                  primary={`${ACTION_LABEL[entry.action]}${entry.step_no ? ` · step ${entry.step_no}` : ""}`}
                  secondary={
                    <>
                      {entry.actor?.display_name ?? "Fortunex ERP"}
                      {entry.on_behalf_of && ` for ${entry.on_behalf_of.display_name}`} · {formatDateTime(entry.occurred_at)}
                      {entry.comment && (
                        <Typography component="span" display="block" variant="body2" color="text.primary">
                          {entry.comment}
                        </Typography>
                      )}
                    </>
                  }
                />
              </ListItem>
            </Box>
          ))}
        </List>
      </CardContent>
    </Card>
  );
}

function Field({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <Box>
      <Typography variant="caption" color="text.secondary">
        {label}
      </Typography>
      <Typography component="div">{value}</Typography>
    </Box>
  );
}

/** One approval request: document, steps, history and the decisions the user may take. */
export function ApprovalRequestPage() {
  const { requestId = "" } = useParams();
  const query = useApprovalRequest(requestId);
  const decision = useApprovalDecision(requestId);
  const [pending, setPending] = useState<ApprovalActionName | null>(null);
  const request = query.data;
  // Ids of teams and people mean nothing to a reader.
  const attributes = Object.entries(request?.attributes ?? {}).filter(([key]) => !key.endsWith("_id"));

  const conflict = decision.error instanceof ApiProblem && decision.error.status === 409;

  const confirm = (comment: string) => {
    if (!request || !pending) return;
    decision.mutate(
      { action: pending, rowVersion: request.row_version, comment },
      {
        onSuccess: () => setPending(null),
        onError: (error) => {
          if (error instanceof ApiProblem && error.status === 409) {
            setPending(null);
            void query.refetch();
          }
        },
      },
    );
  };

  if (query.isLoading) return <Skeleton variant="rounded" height={240} />;
  if (query.error || !request) return <ProblemAlert error={query.error ?? new Error("Not found")} />;

  return (
    <Stack spacing={2}>
      <Stack direction={{ xs: "column", md: "row" }} spacing={1} justifyContent="space-between" alignItems={{ md: "center" }}>
        <Box>
          <Typography variant="overline" color="text.secondary">
            {docTypeLabel(request.doc_type)} · {request.company_code}
          </Typography>
          <Stack direction="row" spacing={1} alignItems="center">
            <Typography variant="h1">{request.subject_ref}</Typography>
            <StatusChip status={request.status} />
          </Stack>
          {request.subject_title && <Typography color="text.secondary">{request.subject_title}</Typography>}
        </Box>
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap role="toolbar" aria-label="Approval commands">
          {BUTTONS.filter((b) => request.available_actions.includes(b.action)).map((b) => (
            <Button
              key={b.action}
              variant={b.variant}
              startIcon={b.icon}
              color={b.action === "reject" ? "error" : "primary"}
              onClick={() => {
                decision.reset();
                setPending(b.action);
              }}
            >
              {b.label}
            </Button>
          ))}
          {request.subject_path && (
            <Button component={RouterLink} to={request.subject_path} startIcon={<OpenInNewOutlined fontSize="small" />}>
              Open document
            </Button>
          )}
        </Stack>
      </Stack>

      {conflict && (
        <Alert severity="warning">Someone acted on this request while you had it open. The latest version is shown below.</Alert>
      )}

      <Card>
        <CardContent>
          <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { xs: "1fr", sm: "repeat(2, 1fr)", lg: "repeat(4, 1fr)" } }}>
            <Field label="Submitted by" value={request.requested_by?.display_name ?? "—"} />
            <Field label="Submitted" value={formatDateTime(request.requested_at, request.time_zone)} />
            <Field label="Completed" value={formatDateTime(request.completed_at, request.time_zone)} />
            <Field label="Policy" value={request.policy_code} />
          </Box>
          {attributes.length > 0 && (
            <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap sx={{ mt: 2 }}>
              {attributes.map(([key, value]) => (
                <Chip key={key} size="small" variant="outlined" label={`${humanize(key)}: ${String(value)}`} />
              ))}
            </Stack>
          )}
        </CardContent>
      </Card>

      <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { xs: "1fr", lg: "3fr 2fr" } }}>
        <StepsCard request={request} />
        <TimelineCard request={request} />
      </Box>

      <DecisionDialog
        key={pending ?? "none"}
        action={pending}
        busy={decision.isPending}
        error={conflict ? null : decision.error}
        onCancel={() => setPending(null)}
        onConfirm={confirm}
      />
    </Stack>
  );
}
