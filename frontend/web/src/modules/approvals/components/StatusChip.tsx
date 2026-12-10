import { Chip } from "@mui/material";

import { humanize, statusColor } from "../format";
import type { RequestStatus, StepStatus } from "../types";

export function StatusChip({ status }: { status: RequestStatus | StepStatus }) {
  const label = status === "CANCELLED" ? "Withdrawn" : humanize(status);
  return <Chip size="small" label={label} color={statusColor(status)} variant={status === "WAITING" ? "outlined" : "filled"} />;
}
