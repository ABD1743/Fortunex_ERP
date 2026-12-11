import { Chip } from "@mui/material";

import { STATUS_COLORS, STATUS_LABELS } from "../format";
import type { PartyStatus } from "../types";

export function PartyStatusChip({ status }: { status: PartyStatus }) {
  return <Chip size="small" color={STATUS_COLORS[status]} label={STATUS_LABELS[status]} variant="outlined" />;
}
