import { Button, Dialog, DialogActions, DialogContent, DialogTitle, Stack, TextField, Typography } from "@mui/material";
import { useState } from "react";

import { useRejectDraft } from "../api";
import type { NewLine } from "../changes";
import { parseSizes } from "../format";
import type { DraftDetail } from "../types";
import { MutationProblem } from "./Findings";

export function RejectDialog({ draft, onClose }: { draft: DraftDetail; onClose: () => void }) {
  const reject = useRejectDraft(draft.id);
  const [reason, setReason] = useState("");
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>Reject this draft?</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <Typography color="text.secondary">The document is kept. Only the draft is closed.</Typography>
          <TextField
            autoFocus
            required
            multiline
            minRows={2}
            label="Reason"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            slotProps={{ htmlInput: { maxLength: 500 } }}
          />
          <MutationProblem error={reject.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          color="error"
          variant="contained"
          disabled={reason.trim().length < 3 || reject.isPending}
          onClick={() => reject.mutate({ row_version: draft.row_version, reason }, { onSuccess: onClose })}
        >
          Reject draft
        </Button>
      </DialogActions>
    </Dialog>
  );
}

export function AddLineDialog({ onClose, onAdd }: { onClose: () => void; onAdd: (line: NewLine) => void }) {
  const [style, setStyle] = useState("");
  const [color, setColor] = useState("");
  const [sizesText, setSizesText] = useState("");
  const [priceText, setPriceText] = useState("");
  const sizes = parseSizes(sizesText);
  const price = Number(priceText);
  const ready = style.trim() !== "" && color.trim() !== "" && sizes !== undefined && price > 0;
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>Add a line</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <TextField autoFocus required label="Style" value={style} onChange={(e) => setStyle(e.target.value)} />
          <TextField required label="Colour" value={color} onChange={(e) => setColor(e.target.value)} />
          <TextField
            required
            label="Sizes"
            placeholder="S=100, M=200"
            value={sizesText}
            error={sizesText !== "" && sizes === undefined}
            helperText="Size and pieces, separated by commas"
            onChange={(e) => setSizesText(e.target.value)}
          />
          <TextField
            required
            label="Unit price"
            value={priceText}
            error={priceText !== "" && !(price > 0)}
            onChange={(e) => setPriceText(e.target.value)}
          />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          disabled={!ready}
          onClick={() => sizes && onAdd({ style: style.trim(), color_name: color.trim(), sizes, unit_price: price })}
        >
          Add line
        </Button>
      </DialogActions>
    </Dialog>
  );
}
