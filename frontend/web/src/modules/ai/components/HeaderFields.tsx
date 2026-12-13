import {
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";

import { formatValue, locatorLabel, parseInput } from "../format";
import type { DraftDetail, DraftField } from "../types";
import { ConfidenceChip } from "./Chips";

interface Props {
  draft: DraftDetail;
  rows: DraftField[];
  editable: boolean;
  edits: Record<string, string>;
  onEdit: (path: string, text: string) => void;
}

/** The order's own fields: value, confidence, where it was found and the matched master record. */
export function HeaderFields({ draft, rows, editable, edits, onEdit }: Props) {
  return (
    <TableContainer>
      <Table size="small" aria-label="Order fields">
        <TableHead>
          <TableRow>
            <TableCell>Field</TableCell>
            <TableCell>Value</TableCell>
            <TableCell>Confidence</TableCell>
            <TableCell>Found at</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {rows.map((field) => {
            const empty = field.value === null || field.value === "";
            const text = edits[field.path] ?? (empty ? "" : String(field.value));
            const match = draft.matches[field.path];
            const isDate = field.path.endsWith("_date") || field.path === "eta";
            return (
              <TableRow key={field.path}>
                <TableCell>
                  {field.label}
                  {field.required && " *"}
                </TableCell>
                <TableCell sx={{ minWidth: 220 }}>
                  {editable ? (
                    <TextField
                      size="small"
                      variant="standard"
                      fullWidth
                      value={text}
                      error={parseInput(field.path, text) === undefined}
                      placeholder={isDate ? "YYYY-MM-DD" : undefined}
                      onChange={(event) => onEdit(field.path, event.target.value)}
                      slotProps={{ htmlInput: { "aria-label": field.label } }}
                    />
                  ) : (
                    formatValue(field.value)
                  )}
                  {match && !empty && (
                    <Typography variant="caption" component="div" color={match.score === 100 ? "text.secondary" : "error"}>
                      {match.label
                        ? `Master data: ${match.code} · ${match.label} (${match.score}%)`
                        : "Not found in master data"}
                    </Typography>
                  )}
                  {field.corrected && (
                    <Typography variant="caption" component="div" color="text.secondary">
                      {field.value === field.extracted_value ? "Confirmed" : "Corrected"}
                      {field.corrected_by ? ` by ${field.corrected_by.name}` : ""}
                      {field.value !== field.extracted_value && `; read as ${formatValue(field.extracted_value)}`}
                    </Typography>
                  )}
                </TableCell>
                <TableCell>
                  {(!empty || field.required) && (
                    <ConfidenceChip
                      confidence={field.confidence}
                      green={draft.green_threshold}
                      amber={draft.amber_threshold}
                    />
                  )}
                </TableCell>
                <TableCell>
                  <Typography variant="body2" color="text.secondary">
                    {empty || field.corrected ? "—" : locatorLabel(field.locator)}
                  </Typography>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </TableContainer>
  );
}
