import AddOutlined from "@mui/icons-material/AddOutlined";
import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  Link,
  Paper,
  Skeleton,
  Stack,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { useState } from "react";
import { Link as RouterLink } from "react-router";

import { formatDate } from "@/modules/masters/format";
import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useCompany } from "@/shared/hooks/companyContext";

import { StandInDialog } from "./components/StandInDialog";
import type { ChipColor } from "./format";
import { type StandIn, useEndStandIn, useStandInOptions, useStandIns } from "./standIn";

const STATUS: Record<StandIn["status"], { label: string; color: ChipColor }> = {
  PLANNED: { label: "Planned", color: "info" },
  ACTIVE: { label: "Active", color: "success" },
  OVER: { label: "Over", color: "default" },
  ENDED: { label: "Ended early", color: "default" },
};

function EndDialog({ row, onClose }: { row: StandIn; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const end = useEndStandIn();
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs">
      <DialogTitle>End this stand-in now?</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <Typography>
            {row.delegate.display_name} can then no longer decide for {row.delegator.display_name}. Decisions already taken stay.
          </Typography>
          <TextField
            label="Reason"
            placeholder="Back at work"
            required
            autoFocus
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            slotProps={{ htmlInput: { maxLength: 300 } }}
          />
          <ProblemAlert error={end.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          disabled={reason.trim().length < 5 || end.isPending}
          onClick={() => end.mutate({ row, reason: reason.trim() }, { onSuccess: onClose })}
        >
          End now
        </Button>
      </DialogActions>
    </Dialog>
  );
}

/** Who decides approvals while an approver is away. Approvers for themself; HR and administrators for others. */
export function StandInPage() {
  const me = useCompany().me?.id;
  const [history, setHistory] = useState(false);
  const [adding, setAdding] = useState<"me" | "others" | null>(null);
  const [ending, setEnding] = useState<StandIn | null>(null);
  const query = useStandIns(!history);
  const options = useStandInOptions("", "", "");
  const approves = (options.data?.people.length ?? 0) > 0 || (options.data?.companies.length ?? 0) > 0;
  const rows = query.data?.results ?? [];
  const name = (person: StandIn["delegate"]) => (person.id === me ? "Me" : person.display_name);

  return (
    <Stack spacing={2}>
      <Box>
        <Link component={RouterLink} to="/approvals" variant="body2" underline="hover">
          Approvals
        </Link>
        <Stack direction={{ xs: "column", sm: "row" }} spacing={1} justifyContent="space-between" alignItems={{ sm: "center" }}>
          <Typography variant="h1">Stand-ins</Typography>
          <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
            {options.data?.can_manage && (
              <Button variant="outlined" startIcon={<AddOutlined />} onClick={() => setAdding("others")}>
                For an approver
              </Button>
            )}
            {approves && (
              <Button variant="contained" startIcon={<AddOutlined />} onClick={() => setAdding("me")}>
                Stand-in for me
              </Button>
            )}
          </Stack>
        </Stack>
        <Typography color="text.secondary">
          When an approver is away, a colleague can decide their approvals for some days. Nothing else is handed over.
        </Typography>
      </Box>
      {options.data && !approves && !options.data.can_manage && (
        <Alert severity="info">You approve no documents, so you have nothing to hand over. If you stand in for someone, it is listed here.</Alert>
      )}
      <ProblemAlert error={query.error ?? options.error} />
      <FormControlLabel control={<Switch checked={history} onChange={(_, on) => setHistory(on)} />} label="Show past stand-ins" />
      {query.isLoading && <Skeleton variant="rounded" height={160} />}
      {query.data && (
        <TableContainer component={Paper}>
          {rows.length === 0 ? (
            <Typography color="text.secondary" sx={{ p: 4, textAlign: "center" }}>
              {history ? "No stand-ins yet." : "Nobody stands in at present."}
            </Typography>
          ) : (
            <Table size="small" aria-label="Stand-ins">
              <TableHead>
                <TableRow>
                  <TableCell>Approver</TableCell>
                  <TableCell>Stand-in</TableCell>
                  <TableCell>Days</TableCell>
                  <TableCell>Approvals</TableCell>
                  <TableCell>Reason</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell />
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((row) => (
                  <TableRow key={row.id} hover>
                    <TableCell>{name(row.delegator)}</TableCell>
                    <TableCell>{name(row.delegate)}</TableCell>
                    <TableCell sx={{ whiteSpace: "nowrap" }}>
                      {formatDate(row.starts_on)} – {formatDate(row.ends_on)}
                    </TableCell>
                    <TableCell>
                      {row.role ? `As ${row.role.name}` : "All"}
                      {row.company ? `, ${row.company.code}` : ""}
                    </TableCell>
                    <TableCell>
                      {row.reason}
                      {row.revoke_reason && (
                        <Typography variant="body2" color="text.secondary">
                          Ended: {row.revoke_reason}
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell>
                      <Chip size="small" {...STATUS[row.status]} />
                    </TableCell>
                    <TableCell align="right">
                      {row.can_end && (
                        <Button size="small" onClick={() => setEnding(row)}>
                          End
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </TableContainer>
      )}
      {adding && <StandInDialog forOthers={adding === "others"} onClose={() => setAdding(null)} />}
      {ending && <EndDialog row={ending} onClose={() => setEnding(null)} />}
    </Stack>
  );
}
