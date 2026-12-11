import { Chip } from "@mui/material";

import { outcomeColor, outcomeLabel, statusColor, statusLabel } from "../format";
import type { Outcome, VersionStatus } from "../types";

export function StatusChip({ status }: { status: VersionStatus }) {
  return <Chip size="small" label={statusLabel(status)} color={statusColor(status)} />;
}

export function OutcomeChip({ outcome }: { outcome: Outcome }) {
  return <Chip size="small" variant="outlined" label={outcomeLabel(outcome)} color={outcomeColor(outcome)} />;
}
