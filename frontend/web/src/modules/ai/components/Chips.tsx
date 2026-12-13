import { Chip, Tooltip } from "@mui/material";

import {
  BAND_COLORS,
  BAND_LABELS,
  bandOf,
  confidenceText,
  DRAFT_STATUS_COLORS,
  DRAFT_STATUS_LABELS,
  RUN_STATUS_COLORS,
  RUN_STATUS_LABELS,
} from "../format";
import type { Band, DraftStatus, RunStatus } from "../types";

export function BandChip({ band, confidence }: { band: Band; confidence?: number }) {
  const label = confidence === undefined ? BAND_LABELS[band] : `${BAND_LABELS[band]} · ${confidenceText(confidence)}`;
  return (
    <Tooltip title="Confidence: the weakest of the document type, each required value and the rules">
      <Chip size="small" label={label} color={BAND_COLORS[band]} variant={band === "GREEN" ? "filled" : "outlined"} />
    </Tooltip>
  );
}

export function ConfidenceChip({ confidence, green, amber }: { confidence: number; green: number; amber: number }) {
  const band = bandOf(confidence, green, amber);
  return <Chip size="small" variant="outlined" color={BAND_COLORS[band]} label={confidenceText(confidence)} />;
}

export function DraftStatusChip({ status }: { status: DraftStatus }) {
  return <Chip size="small" label={DRAFT_STATUS_LABELS[status]} color={DRAFT_STATUS_COLORS[status]} />;
}

export function RunStatusChip({ status }: { status: RunStatus }) {
  return <Chip size="small" variant="outlined" label={RUN_STATUS_LABELS[status]} color={RUN_STATUS_COLORS[status]} />;
}
