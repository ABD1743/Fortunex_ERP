import { Alert, AlertTitle, Box, Button, Link } from "@mui/material";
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

/** The engine returned a value the document does not show: a person corrects it or confirms it. */
const NOT_IN_DOCUMENT = "ORD-NOT-IN-DOCUMENT";

interface Finding {
  message: string;
  /** The field a reviewer can confirm as it stands. */
  confirm?: string;
}

interface FindingsProps {
  draft: DraftDetail;
  /** Confirm one field's value after looking at the document; absent when the draft cannot change now. */
  onConfirm?: (path: string) => void;
}

/** Validation errors and rule results: errors block approval, warnings need a look. */
export function Findings({ draft, onConfirm }: FindingsProps) {
  const errors: Finding[] = [
    ...draft.validation_issues.map((i) => ({ message: i.message })),
    ...draft.rule_results
      .filter((r) => r.outcome === "ERROR")
      .map((r) => ({ message: r.message, confirm: r.code === NOT_IN_DOCUMENT ? r.paths[0] : undefined })),
  ];
  const warnings = draft.rule_results.filter((r) => r.outcome === "WARNING").map((r) => ({ message: r.message }));
  return (
    <>
      <FindingList
        severity="error"
        title="Correct these before sending for approval"
        findings={errors}
        onConfirm={onConfirm}
      />
      <FindingList severity="warning" title="Check these" findings={warnings} />
    </>
  );
}

interface FindingListProps {
  severity: "error" | "warning";
  title: string;
  findings: Finding[];
  onConfirm?: (path: string) => void;
}

function FindingList({ severity, title, findings, onConfirm }: FindingListProps) {
  const unique = [...new Map(findings.map((f) => [f.message, f])).values()];
  if (unique.length === 0) return null;
  return (
    <Alert severity={severity}>
      <AlertTitle>{title}</AlertTitle>
      <Box component="ul" sx={{ m: 0, pl: 2 }}>
        {unique.map(({ message, confirm }) => (
          <li key={message}>
            {message}
            {confirm && onConfirm && (
              <Button size="small" aria-label={`Confirm: ${message}`} onClick={() => onConfirm(confirm)} sx={{ ml: 1 }}>
                Confirm value
              </Button>
            )}
          </li>
        ))}
      </Box>
    </Alert>
  );
}
