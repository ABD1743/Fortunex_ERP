import {
  Link,
  MenuItem,
  Paper,
  Skeleton,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { useState } from "react";
import { Link as RouterLink } from "react-router";

import { ApiProblem } from "@/shared/api/problem";
import { ProblemAlert } from "@/shared/components/ProblemAlert";

import { useQueue } from "./api";
import { StatusChip } from "./components/StatusChip";
import { formatDateTime } from "./format";

const PAGE_SIZE = 50;
const STATUSES = ["", "PENDING", "RUNNING", "FAILED", "DONE"] as const;
const STAGE_LABELS: Record<string, string> = { SCAN: "Malware scan", UNPACK: "Unpack", READ: "Read / OCR", CLASSIFY: "Classify" };

/** Processing queue for support (permission documents.manage). */
export function ProcessingQueuePage() {
  const [status, setStatus] = useState<string>("FAILED");
  const [page, setPage] = useState(1);
  const query = useQueue(status, page);
  const forbidden = query.error instanceof ApiProblem && query.error.status === 403;

  return (
    <Stack spacing={2}>
      <Typography variant="h1">Document processing</Typography>
      <TextField
        select
        label="Status"
        value={status}
        onChange={(event) => {
          setPage(1);
          setStatus(event.target.value);
        }}
        sx={{ maxWidth: 220 }}
      >
        {STATUSES.map((s) => (
          <MenuItem key={s} value={s}>
            {s ? s.charAt(0) + s.slice(1).toLowerCase() : "All"}
          </MenuItem>
        ))}
      </TextField>
      {forbidden ? (
        <Typography color="text.secondary">You need the documents.manage permission to see the processing queue.</Typography>
      ) : (
        <ProblemAlert error={query.error} />
      )}
      {query.isLoading && <Skeleton variant="rounded" height={240} />}
      {query.data && (
        <Paper>
          {query.data.results.length === 0 ? (
            <Typography color="text.secondary" sx={{ p: 4, textAlign: "center" }}>
              No jobs.
            </Typography>
          ) : (
            <TableContainer>
              <Table size="small" aria-label="Processing jobs">
                <TableHead>
                  <TableRow>
                    <TableCell>Document</TableCell>
                    <TableCell>Stage</TableCell>
                    <TableCell>Job</TableCell>
                    <TableCell>Document status</TableCell>
                    <TableCell align="right">Attempts</TableCell>
                    <TableCell>Next try</TableCell>
                    <TableCell>Last error</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {query.data.results.map((job) => (
                    <TableRow key={job.id} hover>
                      <TableCell>
                        <Link component={RouterLink} to={`/documents/${job.document_id}`} underline="hover">
                          {job.document_title}
                        </Link>
                        <Typography variant="body2" color="text.secondary">
                          {job.original_name}
                        </Typography>
                      </TableCell>
                      <TableCell>{STAGE_LABELS[job.stage] ?? job.stage}</TableCell>
                      <TableCell>{job.status.charAt(0) + job.status.slice(1).toLowerCase()}</TableCell>
                      <TableCell>
                        <StatusChip status={job.version_status} />
                      </TableCell>
                      <TableCell align="right">{job.attempts}</TableCell>
                      <TableCell>{job.status === "PENDING" ? formatDateTime(job.next_attempt_at) : "—"}</TableCell>
                      <TableCell sx={{ maxWidth: 360 }}>{job.last_error}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
          {query.data.count > PAGE_SIZE && (
            <TablePagination
              component="div"
              count={query.data.count}
              page={page - 1}
              rowsPerPage={PAGE_SIZE}
              rowsPerPageOptions={[PAGE_SIZE]}
              onPageChange={(_, next) => setPage(next + 1)}
            />
          )}
        </Paper>
      )}
    </Stack>
  );
}
