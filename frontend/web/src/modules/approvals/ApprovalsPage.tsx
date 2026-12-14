import SwapHorizOutlined from "@mui/icons-material/SwapHorizOutlined";
import {
  Box,
  Button,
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
import { useState } from "react";
import { Link as RouterLink, useSearchParams } from "react-router";

import { ProblemAlert } from "@/shared/components/ProblemAlert";

import { useApprovalRequests, useInbox } from "./api";
import { DeadlineChip } from "./components/DeadlineChip";
import { StatusChip } from "./components/StatusChip";
import { docTypeLabel, formatDateTime } from "./format";
import type { ApprovalBox, ApprovalRequestSummary, InboxItem, RequestStatus } from "./types";

const PAGE_SIZE = 50; // server page size (StandardPagination)
type TabKey = "inbox" | "submitted" | "handled";
const TABS: { key: TabKey; label: string }[] = [
  { key: "inbox", label: "Waiting for me" },
  { key: "submitted", label: "Submitted by me" },
  { key: "handled", label: "Handled by me" },
];
const STATUSES: (RequestStatus | "")[] = ["", "PENDING", "APPROVED", "REJECTED", "RETURNED", "CANCELLED"];

function DocumentCell({ request }: { request: ApprovalRequestSummary }) {
  return (
    <>
      <Link component={RouterLink} to={`/approvals/${request.id}`} fontWeight={600} underline="hover">
        {request.subject_ref}
      </Link>
      <Typography variant="body2" color="text.secondary" noWrap sx={{ maxWidth: 360 }}>
        {request.subject_title || docTypeLabel(request.doc_type)}
      </Typography>
    </>
  );
}

function InboxTable({ items }: { items: InboxItem[] }) {
  if (items.length === 0) {
    return <EmptyState text="Nothing is waiting for your approval." />;
  }
  return (
    <Table size="small" aria-label="Approvals waiting for me">
      <TableHead>
        <TableRow>
          <TableCell>Document</TableCell>
          <TableCell>Type</TableCell>
          <TableCell>Company</TableCell>
          <TableCell>Step</TableCell>
          <TableCell>Submitted by</TableCell>
          <TableCell>Due</TableCell>
          <TableCell>Deadline</TableCell>
        </TableRow>
      </TableHead>
      <TableBody>
        {items.map((item) => (
          <TableRow key={item.step_id} hover>
            <TableCell>
              <DocumentCell request={item.request} />
            </TableCell>
            <TableCell>{docTypeLabel(item.request.doc_type)}</TableCell>
            <TableCell>{item.request.company_code}</TableCell>
            <TableCell>
              {item.name}
              {item.on_behalf_of && (
                <Typography variant="body2" color="text.secondary">
                  For {item.on_behalf_of}
                </Typography>
              )}
            </TableCell>
            <TableCell>{item.request.requested_by?.display_name ?? "—"}</TableCell>
            <TableCell>{formatDateTime(item.due_at)}</TableCell>
            <TableCell>
              <DeadlineChip dueAt={item.due_at} isEscalated={item.is_escalated} />
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function RequestsTable({ items, emptyText }: { items: ApprovalRequestSummary[]; emptyText: string }) {
  if (items.length === 0) return <EmptyState text={emptyText} />;
  return (
    <Table size="small" aria-label="Approval requests">
      <TableHead>
        <TableRow>
          <TableCell>Document</TableCell>
          <TableCell>Type</TableCell>
          <TableCell>Company</TableCell>
          <TableCell>Status</TableCell>
          <TableCell>Current step</TableCell>
          <TableCell>Submitted</TableCell>
          <TableCell>Completed</TableCell>
        </TableRow>
      </TableHead>
      <TableBody>
        {items.map((r) => (
          <TableRow key={r.id} hover>
            <TableCell>
              <DocumentCell request={r} />
            </TableCell>
            <TableCell>{docTypeLabel(r.doc_type)}</TableCell>
            <TableCell>{r.company_code}</TableCell>
            <TableCell>
              <StatusChip status={r.status} />
            </TableCell>
            <TableCell>
              {r.current_step ? (
                <Stack direction="row" spacing={1} alignItems="center">
                  <span>{r.current_step.name}</span>
                  <DeadlineChip dueAt={r.current_step.due_at} isEscalated={r.current_step.is_escalated} />
                </Stack>
              ) : (
                "—"
              )}
            </TableCell>
            <TableCell>{formatDateTime(r.requested_at)}</TableCell>
            <TableCell>{formatDateTime(r.completed_at)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function EmptyState({ text }: { text: string }) {
  return (
    <Box sx={{ p: 4, textAlign: "center" }}>
      <Typography color="text.secondary">{text}</Typography>
    </Box>
  );
}

function Pager({ count, page, onPage }: { count: number; page: number; onPage: (page: number) => void }) {
  if (count <= PAGE_SIZE) return null;
  return (
    <TablePagination
      component="div"
      count={count}
      page={page - 1}
      rowsPerPage={PAGE_SIZE}
      rowsPerPageOptions={[PAGE_SIZE]}
      onPageChange={(_, next) => onPage(next + 1)}
    />
  );
}

function InboxPanel() {
  const [page, setPage] = useState(1);
  const query = useInbox(page);
  return (
    <Panel error={query.error} loading={query.isLoading}>
      {query.data && (
        <>
          <InboxTable items={query.data.results} />
          <Pager count={query.data.count} page={page} onPage={setPage} />
        </>
      )}
    </Panel>
  );
}

function RequestsPanel({ box }: { box: ApprovalBox }) {
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<RequestStatus | "">("");
  const query = useApprovalRequests(box, status, page);
  return (
    <Stack spacing={1.5}>
      <TextField
        select
        label="Status"
        value={status}
        onChange={(e) => {
          setStatus(e.target.value as RequestStatus | "");
          setPage(1);
        }}
        sx={{ width: 200 }}
      >
        {STATUSES.map((s) => (
          <MenuItem key={s || "all"} value={s}>
            {s ? (s === "CANCELLED" ? "Withdrawn" : s.charAt(0) + s.slice(1).toLowerCase()) : "All"}
          </MenuItem>
        ))}
      </TextField>
      <Panel error={query.error} loading={query.isLoading}>
        {query.data && (
          <>
            <RequestsTable
              items={query.data.results}
              emptyText={box === "submitted" ? "You have not sent anything for approval." : "No approvals handled yet."}
            />
            <Pager count={query.data.count} page={page} onPage={setPage} />
          </>
        )}
      </Panel>
    </Stack>
  );
}

function Panel({ error, loading, children }: { error: unknown; loading: boolean; children: React.ReactNode }) {
  return (
    <Stack spacing={1}>
      <ProblemAlert error={error} />
      {loading && <Skeleton variant="rounded" height={160} />}
      <TableContainer component={Paper}>{children}</TableContainer>
    </Stack>
  );
}

/** Approvals work list: what waits for me (SOP Day-N deadlines first), what I sent, what I handled. */
export function ApprovalsPage() {
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((t) => t.key === params.get("tab"))?.key ?? "inbox") as TabKey;

  return (
    <Stack spacing={2}>
      <Stack direction="row" spacing={1} alignItems="center" justifyContent="space-between">
        <Typography variant="h1">Approvals</Typography>
        <Button component={RouterLink} to="/approvals/stand-in" variant="outlined" startIcon={<SwapHorizOutlined />}>
          Stand-ins
        </Button>
      </Stack>
      <Tabs value={tab} onChange={(_, value: TabKey) => setParams(value === "inbox" ? {} : { tab: value })} aria-label="Approval lists">
        {TABS.map((t) => (
          <Tab key={t.key} value={t.key} label={t.label} />
        ))}
      </Tabs>
      {tab === "inbox" && <InboxPanel />}
      {tab === "submitted" && <RequestsPanel key="submitted" box="submitted" />}
      {tab === "handled" && <RequestsPanel key="handled" box="handled" />}
    </Stack>
  );
}
