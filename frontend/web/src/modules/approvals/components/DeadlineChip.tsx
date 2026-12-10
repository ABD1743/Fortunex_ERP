import { Chip, Tooltip } from "@mui/material";

import { DEADLINE_COLOR, DEADLINE_LABEL, deadlineState, formatDateTime } from "../format";

/** SOP deadline of a pending step (rule R41: reminder at the deadline, escalation the next day). */
export function DeadlineChip({ dueAt, isEscalated }: { dueAt: string | null; isEscalated: boolean }) {
  const state = deadlineState(dueAt, isEscalated);
  return (
    <Tooltip title={dueAt ? `Due ${formatDateTime(dueAt)}` : "No deadline"}>
      <Chip size="small" label={DEADLINE_LABEL[state]} color={DEADLINE_COLOR[state]} variant={state === "on_track" ? "outlined" : "filled"} />
    </Tooltip>
  );
}
