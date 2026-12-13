import DeleteOutline from "@mui/icons-material/DeleteOutline";
import UndoOutlined from "@mui/icons-material/UndoOutlined";
import {
  IconButton,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
} from "@mui/material";

import { confidenceText, formatMoney, formatNumber, formatValue, locatorLabel, parseInput, sizesOf } from "../format";
import type { DraftDetail, DraftField, FieldValue, OrderLine } from "../types";
import { ConfidenceChip } from "./Chips";

const TEXT_COLUMNS = [
  { name: "style", label: "Style" },
  { name: "color_name", label: "Colour" },
] as const;

interface Props {
  draft: DraftDetail;
  fields: Map<string, DraftField>;
  editable: boolean;
  edits: Record<string, string>;
  removed: Set<string>;
  onEdit: (path: string, text: string) => void;
  onToggleRemove: (lineKey: string) => void;
}

/** Order lines, one row per style and colour, one column per size. */
export function LinesTable({ draft, fields, editable, edits, removed, onEdit, onToggleRemove }: Props) {
  const lines = draft.payload.lines ?? [];
  const sizes = sizesOf(lines);

  const cell = (line: OrderLine, name: string, label: string, value: FieldValue, width: number) => {
    if (!editable || removed.has(line.key)) return formatValue(value);
    const path = `lines.${line.key}.${name}`;
    const field = fields.get(path);
    const text = edits[path] ?? (value === null ? "" : String(value));
    const low = field !== undefined && field.confidence < draft.amber_threshold;
    const isText = name === "style" || name === "color_name";
    return (
      <Tooltip title={field ? `${confidenceText(field.confidence)} · ${locatorLabel(field.locator)}` : ""}>
        <TextField
          size="small"
          variant="standard"
          value={text}
          error={low || parseInput(path, text) === undefined}
          onChange={(event) => onEdit(path, event.target.value)}
          slotProps={{ htmlInput: { "aria-label": `${label}, line ${line.key}` } }}
          sx={{ width, "& input": { textAlign: isText ? "left" : "right" } }}
        />
      </Tooltip>
    );
  };

  return (
    <TableContainer>
      <Table size="small" aria-label="Order lines">
        <TableHead>
          <TableRow>
            {TEXT_COLUMNS.map((c) => (
              <TableCell key={c.name}>{c.label}</TableCell>
            ))}
            {sizes.map((size) => (
              <TableCell key={size} align="right">
                {size}
              </TableCell>
            ))}
            <TableCell align="right">Quantity</TableCell>
            <TableCell align="right">Unit price</TableCell>
            <TableCell align="right">Amount</TableCell>
            <TableCell>Confidence</TableCell>
            {editable && <TableCell />}
          </TableRow>
        </TableHead>
        <TableBody>
          {lines.map((line) => {
            const gone = removed.has(line.key);
            const scores = [...fields.values()]
              .filter((f) => f.required && f.path.startsWith(`lines.${line.key}.`))
              .map((f) => f.confidence);
            return (
              <TableRow key={line.key} sx={gone ? { opacity: 0.5, textDecoration: "line-through" } : undefined}>
                {TEXT_COLUMNS.map((c) => (
                  <TableCell key={c.name}>{cell(line, c.name, c.label, line[c.name] ?? null, 120)}</TableCell>
                ))}
                {sizes.map((size) => (
                  <TableCell key={size} align="right">
                    {cell(line, `sizes.${size}`, `Size ${size}`, line.sizes?.[size] ?? null, 64)}
                  </TableCell>
                ))}
                <TableCell align="right">{formatNumber(line.quantity)}</TableCell>
                <TableCell align="right">{cell(line, "unit_price", "Unit price", line.unit_price ?? null, 72)}</TableCell>
                <TableCell align="right">
                  {editable && !gone ? cell(line, "amount", "Amount", line.amount ?? null, 90) : formatMoney(line.amount)}
                </TableCell>
                <TableCell>
                  {scores.length > 0 && (
                    <ConfidenceChip
                      confidence={Math.min(...scores)}
                      green={draft.green_threshold}
                      amber={draft.amber_threshold}
                    />
                  )}
                </TableCell>
                {editable && (
                  <TableCell padding="checkbox">
                    <IconButton
                      size="small"
                      aria-label={`${gone ? "Keep" : "Remove"} line ${line.key}`}
                      onClick={() => onToggleRemove(line.key)}
                    >
                      {gone ? <UndoOutlined fontSize="small" /> : <DeleteOutline fontSize="small" />}
                    </IconButton>
                  </TableCell>
                )}
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </TableContainer>
  );
}
