import { Button, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, TextField } from "@mui/material";
import { useState } from "react";

import { ProblemAlert } from "@/shared/components/ProblemAlert";

import { MAX_COMMENT, REASON_REQUIRED } from "../format";
import type { ApprovalActionName } from "../types";

const COPY: Record<ApprovalActionName, { title: string; text: string; confirm: string; color: "primary" | "error" | "warning" }> = {
  approve: { title: "Approve", text: "Approve this step. Add a remark if useful.", confirm: "Approve", color: "primary" },
  reject: {
    title: "Reject",
    text: "Rejecting ends the approval. The submitter sees your reason.",
    confirm: "Reject",
    color: "error",
  },
  return: {
    title: "Return for correction",
    text: "The document goes back to the submitter, who can correct it and submit again.",
    confirm: "Return",
    color: "warning",
  },
  withdraw: {
    title: "Withdraw request",
    text: "Take the document back from approval, for example to correct it.",
    confirm: "Withdraw",
    color: "warning",
  },
};

export interface DecisionDialogProps {
  action: ApprovalActionName | null;
  busy: boolean;
  error: unknown;
  onCancel: () => void;
  onConfirm: (comment: string) => void;
}

export function DecisionDialog({ action, busy, error, onCancel, onConfirm }: DecisionDialogProps) {
  const [comment, setComment] = useState("");
  const [touched, setTouched] = useState(false);
  if (!action) return null;

  const copy = COPY[action];
  const required = REASON_REQUIRED.has(action);
  const missing = required && comment.trim() === "";
  const tooLong = comment.length > MAX_COMMENT;
  const close = () => {
    setComment("");
    setTouched(false);
    onCancel();
  };

  return (
    <Dialog open onClose={busy ? undefined : close} fullWidth maxWidth="sm" aria-labelledby="decision-title">
      <DialogTitle id="decision-title">{copy.title}</DialogTitle>
      <DialogContent>
        <DialogContentText sx={{ mb: 2 }}>{copy.text}</DialogContentText>
        <ProblemAlert error={error} />
        <TextField
          label={required ? "Reason" : "Remark (optional)"}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          onBlur={() => setTouched(true)}
          required={required}
          error={(touched && missing) || tooLong}
          helperText={tooLong ? `At most ${MAX_COMMENT} characters.` : touched && missing ? "Give the reason, so the submitter can act on it." : " "}
          multiline
          minRows={3}
          fullWidth
          autoFocus
          sx={{ mt: 1 }}
        />
      </DialogContent>
      <DialogActions>
        <Button onClick={close} disabled={busy}>
          Cancel
        </Button>
        <Button
          variant="contained"
          color={copy.color}
          disabled={busy || missing || tooLong}
          onClick={() => onConfirm(comment.trim())}
        >
          {copy.confirm}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
