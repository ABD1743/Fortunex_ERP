import { Alert, AlertTitle, Box, Link } from "@mui/material";
import { Link as RouterLink } from "react-router";

import { ApiProblem } from "@/shared/api/problem";
import { ProblemAlert } from "@/shared/components/ProblemAlert";

import { docTypeLabel, formatDateTime } from "../format";
import type { DraftDetail } from "../types";

/** API problems, with the reasons for each refused change. */
export function MutationProblem({ error }: { error: unknown }) {
  const details = error instanceof ApiProblem ? Object.values(error.fieldErrors).flat() : [];
  return (
    <>
      <ProblemAlert error={error} />
      {details.map((message) => (
        <Alert key={message} severity="error">
          {message}
        </Alert>
      ))}
    </>
  );
}

/** Where the draft is in Review → Approval → ERP save. */
export function StatusAlert({ draft }: { draft: DraftDetail }) {
  switch (draft.status) {
    case "PENDING_APPROVAL":
      return (
        <Alert severity="info">
          Sent by {draft.submitted_by?.name ?? "a reviewer"} on {formatDateTime(draft.submitted_at)}.{" "}
          {draft.approval_request_id && (
            <Link component={RouterLink} to={`/approvals/${draft.approval_request_id}`}>
              Open the approval request
            </Link>
          )}
        </Alert>
      );
    case "SAVED":
      return (
        <Alert severity="success">
          Approved and saved as{" "}
          {draft.saved_path.startsWith("/") ? (
            <Link component={RouterLink} to={draft.saved_path}>
              {draft.saved_ref}
            </Link>
          ) : (
            draft.saved_ref
          )}
          .
        </Alert>
      );
    case "REJECTED":
      return <Alert severity="warning">Rejected: {draft.status_reason}</Alert>;
    case "SUPERSEDED":
      return <Alert severity="warning">The document was read again. Review the newer draft instead.</Alert>;
    case "READY_FOR_REVIEW":
      return (
        <>
          {draft.status_reason && <Alert severity="warning">{draft.status_reason}</Alert>}
          {!draft.target && (
            <Alert severity="info">
              No ERP module saves {docTypeLabel(draft.doc_type)} drafts yet. You can check, correct or reject this draft,
              but not send it for approval.
            </Alert>
          )}
        </>
      );
  }
}

/** Validation errors and rule results: errors block approval, warnings need a look. */
export function Findings({ draft }: { draft: DraftDetail }) {
  const errors = [
    ...draft.validation_issues.map((i) => i.message),
    ...draft.rule_results.filter((r) => r.outcome === "ERROR").map((r) => r.message),
  ];
  const warnings = draft.rule_results.filter((r) => r.outcome === "WARNING").map((r) => r.message);
  return (
    <>
      <FindingList severity="error" title="Correct these before sending for approval" messages={errors} />
      <FindingList severity="warning" title="Check these" messages={warnings} />
    </>
  );
}

function FindingList({ severity, title, messages }: { severity: "error" | "warning"; title: string; messages: string[] }) {
  const unique = [...new Set(messages)];
  if (unique.length === 0) return null;
  return (
    <Alert severity={severity}>
      <AlertTitle>{title}</AlertTitle>
      <Box component="ul" sx={{ m: 0, pl: 2 }}>
        {unique.map((message) => (
          <li key={message}>{message}</li>
        ))}
      </Box>
    </Alert>
  );
}
