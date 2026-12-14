import UploadFileOutlined from "@mui/icons-material/UploadFileOutlined";
import {
  Box,
  Button,
  InputAdornment,
  Link,
  MenuItem,
  Paper,
  Skeleton,
  Stack,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";
import SearchOutlined from "@mui/icons-material/SearchOutlined";
import { useState } from "react";
import { Link as RouterLink, useSearchParams } from "react-router";

import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useAccess } from "@/shared/hooks/access";

import { type DraftFilters, useDrafts, useRequestExtraction, useRuns } from "./api";
import { AiStatusBanner } from "./components/AiStatusBanner";
import { BandChip, DraftStatusChip, RunStatusChip } from "./components/Chips";
import { docTypeLabel, engineLabel, formatDateTime, formatMoney, formatNumber } from "./format";
import type { Band } from "./types";

const PAGE_SIZE = 50;

const VIEWS = [
  { key: "review", label: "To review", status: "READY_FOR_REVIEW" },
  { key: "approval", label: "Waiting for approval", status: "PENDING_APPROVAL" },
  { key: "done", label: "Saved or rejected", status: "SAVED,REJECTED" },
  { key: "runs", label: "Reading log", status: "" },
] as const;

type ViewKey = (typeof VIEWS)[number]["key"];

/**
 * Document Inbox: what AI Platform Core read from incoming documents. Every draft waits for a person;
 * nothing reaches the ERP before review and approval.
 */
export function DocumentInboxPage() {
  const [params, setParams] = useSearchParams();
  const { can } = useAccess();
  const view = (VIEWS.find((v) => v.key === params.get("view"))?.key ?? "review") as ViewKey;

  return (
    <Stack spacing={2}>
      <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" spacing={1}>
        <Box>
          <Typography variant="h1">Document Inbox</Typography>
          <Typography color="text.secondary">
            Drafts read from buyer documents. Check each one, correct it and send it for approval.
          </Typography>
        </Box>
        {can("documents.upload") && (
          <Box>
            <Button variant="contained" startIcon={<UploadFileOutlined />} component={RouterLink} to="/documents/upload">
              Upload documents
            </Button>
          </Box>
        )}
      </Stack>
      <AiStatusBanner />
      <Tabs
        value={view}
        onChange={(_, next: ViewKey) => setParams(next === "review" ? {} : { view: next })}
        aria-label="Inbox views"
      >
        {VIEWS.map((v) => (
          <Tab key={v.key} value={v.key} label={v.label} />
        ))}
      </Tabs>
      {view === "runs" ? <RunsTable /> : <DraftsTable status={VIEWS.find((v) => v.key === view)!.status} />}
    </Stack>
  );
}

function DraftsTable({ status }: { status: string }) {
  const [band, setBand] = useState<"" | Band>("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const filters: DraftFilters = { status, band, search };
  const query = useDrafts(filters, page);

  return (
    <Stack spacing={2}>
      <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
        <TextField
          label="Search"
          placeholder="PO number or buyer"
          value={search}
          onChange={(event) => {
            setPage(1);
            setSearch(event.target.value);
          }}
          slotProps={{
            input: {
              startAdornment: (
                <InputAdornment position="start">
                  <SearchOutlined fontSize="small" />
                </InputAdornment>
              ),
            },
          }}
          sx={{ minWidth: 280 }}
        />
        <TextField
          select
          label="Confidence"
          value={band}
          onChange={(event) => {
            setPage(1);
            setBand(event.target.value as "" | Band);
          }}
          sx={{ minWidth: 180 }}
        >
          <MenuItem value="">All</MenuItem>
          <MenuItem value="GREEN">High</MenuItem>
          <MenuItem value="AMBER">Check</MenuItem>
          <MenuItem value="RED">Low</MenuItem>
        </TextField>
      </Stack>
      <ProblemAlert error={query.error} />
      {query.isLoading && <Skeleton variant="rounded" height={240} />}
      {query.data && (
        <Paper>
          {query.data.results.length === 0 ? (
            <Typography color="text.secondary" sx={{ p: 4, textAlign: "center" }}>
              No drafts here.
            </Typography>
          ) : (
            <TableContainer>
              <Table size="small" aria-label="Drafts">
                <TableHead>
                  <TableRow>
                    <TableCell>Draft</TableCell>
                    <TableCell>Buyer</TableCell>
                    <TableCell>Team</TableCell>
                    <TableCell>Type</TableCell>
                    <TableCell align="right">Quantity</TableCell>
                    <TableCell align="right">Amount</TableCell>
                    <TableCell>Read by</TableCell>
                    <TableCell>Confidence</TableCell>
                    <TableCell>Status</TableCell>
                    <TableCell>Received</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {query.data.results.map((draft) => (
                    <TableRow key={draft.id} hover>
                      <TableCell>
                        <Link component={RouterLink} to={`/ai/drafts/${draft.id}`} underline="hover">
                          {draft.reference}
                        </Link>
                        <Typography variant="body2" color="text.secondary" noWrap sx={{ maxWidth: 260 }}>
                          {draft.file_name}
                        </Typography>
                      </TableCell>
                      <TableCell>{draft.buyer_name || "—"}</TableCell>
                      <TableCell>{draft.business_team?.name ?? "No team yet"}</TableCell>
                      <TableCell>{docTypeLabel(draft.doc_type)}</TableCell>
                      <TableCell align="right">{formatNumber(draft.total_quantity)}</TableCell>
                      <TableCell align="right">{formatMoney(draft.total_amount, draft.currency)}</TableCell>
                      <TableCell>{engineLabel(draft.engine, draft.reader)}</TableCell>
                      <TableCell>
                        <BandChip band={draft.band} confidence={Number(draft.confidence)} />
                      </TableCell>
                      <TableCell>
                        <Stack spacing={0.5} alignItems="flex-start">
                          <DraftStatusChip status={draft.status} />
                          {draft.blocking && draft.status === "READY_FOR_REVIEW" && (
                            <Typography variant="caption" color="error">
                              Has errors
                            </Typography>
                          )}
                        </Stack>
                      </TableCell>
                      <TableCell>{formatDateTime(draft.created_at)}</TableCell>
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

const RUN_FILTERS = [
  { value: "", label: "All" },
  { value: "NO_READER,FAILED", label: "Needs attention" },
  { value: "QUEUED,RUNNING", label: "In progress" },
] as const;

function RunsTable() {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const query = useRuns(status, page);
  const readAgain = useRequestExtraction();
  const { can } = useAccess();

  return (
    <Stack spacing={2}>
      <TextField
        select
        label="Show"
        value={status}
        onChange={(event) => {
          setPage(1);
          setStatus(event.target.value);
        }}
        sx={{ maxWidth: 240 }}
      >
        {RUN_FILTERS.map((f) => (
          <MenuItem key={f.value} value={f.value}>
            {f.label}
          </MenuItem>
        ))}
      </TextField>
      <ProblemAlert error={query.error ?? readAgain.error} />
      {query.isLoading && <Skeleton variant="rounded" height={240} />}
      {query.data && (
        <Paper>
          {query.data.results.length === 0 ? (
            <Typography color="text.secondary" sx={{ p: 4, textAlign: "center" }}>
              Nothing has been read yet.
            </Typography>
          ) : (
            <TableContainer>
              <Table size="small" aria-label="Reading log">
                <TableHead>
                  <TableRow>
                    <TableCell>Document</TableCell>
                    <TableCell>Type</TableCell>
                    <TableCell>Read by</TableCell>
                    <TableCell>Status</TableCell>
                    <TableCell align="right">Drafts</TableCell>
                    <TableCell>Note</TableCell>
                    <TableCell>Started</TableCell>
                    <TableCell />
                  </TableRow>
                </TableHead>
                <TableBody>
                  {query.data.results.map((run) => (
                    <TableRow key={run.id} hover>
                      <TableCell>
                        <Link component={RouterLink} to={`/documents/${run.document_id}`} underline="hover">
                          {run.document_title}
                        </Link>
                        <Typography variant="body2" color="text.secondary">
                          {run.file_name} · v{run.version_no}
                        </Typography>
                      </TableCell>
                      <TableCell>{docTypeLabel(run.doc_type)}</TableCell>
                      <TableCell>{engineLabel(run.engine, run.reader)}</TableCell>
                      <TableCell>
                        <RunStatusChip status={run.status} />
                      </TableCell>
                      <TableCell align="right">{run.draft_count}</TableCell>
                      <TableCell sx={{ maxWidth: 380 }}>{run.error_message || "—"}</TableCell>
                      <TableCell>{formatDateTime(run.started_at ?? run.created_at)}</TableCell>
                      <TableCell align="right">
                        {can("ai.run_extraction") && run.status !== "QUEUED" && run.status !== "RUNNING" && (
                          <Button
                            size="small"
                            aria-label={`Read ${run.file_name} again`}
                            disabled={readAgain.isPending}
                            onClick={() => readAgain.mutate(run.version_id)}
                          >
                            Read again
                          </Button>
                        )}
                      </TableCell>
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
