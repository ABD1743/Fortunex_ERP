import AddOutlined from "@mui/icons-material/AddOutlined";
import AutoAwesomeOutlined from "@mui/icons-material/AutoAwesomeOutlined";
import {
  Button,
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
  Tooltip,
  Typography,
} from "@mui/material";
import { useEffect, useState } from "react";
import { Link as RouterLink, useNavigate, useSearchParams } from "react-router";

import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useAccess } from "@/shared/hooks/access";

import { type PartyFilters, useParties } from "./api";
import { PartyStatusChip } from "./components/PartyStatusChip";
import { type PartyKind, ROLE_LABELS, STATUS_LABELS } from "./format";
import { PartyFormDialog } from "./PartyFormDialog";
import type { PartyStatus } from "./types";

const PAGE_SIZE = 50; // server page size (StandardPagination)
const STATUSES = Object.keys(STATUS_LABELS) as PartyStatus[];

/** Buyers, brands, suppliers or factories: the parties holding one role. */
export function PartyListPage({ kind }: { kind: PartyKind }) {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const [search, setSearch] = useState(params.get("search") ?? "");
  const [page, setPage] = useState(1);
  const { can } = useAccess();
  const [creating, setCreating] = useState(false);
  const filters: PartyFilters = {
    role: kind.role,
    status: (params.get("status") ?? "") as PartyStatus | "",
    search: params.get("search") ?? "",
  };
  const query = useParties(filters, page);

  const setParam = (name: string, value: string) => {
    setPage(1);
    setParams((current) => {
      const next = new URLSearchParams(current);
      if (value) next.set(name, value);
      else next.delete(name);
      return next;
    });
  };

  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (search !== (params.get("search") ?? "")) setParam("search", search);
    }, 400);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- debounce on typing only
  }, [search]);

  return (
    <Stack spacing={2}>
      <Stack direction="row" alignItems="center" justifyContent="space-between">
        <Typography variant="h1">{kind.title}</Typography>
        {can("masters.edit_parties") && (
          <Button variant="contained" startIcon={<AddOutlined />} onClick={() => setCreating(true)}>
            New {kind.singular}
          </Button>
        )}
      </Stack>
      <Paper sx={{ p: 2 }}>
        <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
          <TextField
            label="Search"
            placeholder="Code, name or tax id"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            sx={{ minWidth: 280 }}
          />
          <TextField
            select
            label="Status"
            value={filters.status}
            onChange={(event) => setParam("status", event.target.value)}
            sx={{ minWidth: 220 }}
          >
            <MenuItem value="">All statuses</MenuItem>
            {STATUSES.map((s) => (
              <MenuItem key={s} value={s}>
                {STATUS_LABELS[s]}
              </MenuItem>
            ))}
          </TextField>
        </Stack>
      </Paper>
      <ProblemAlert error={query.error} />
      {query.isLoading && <Skeleton variant="rounded" height={240} />}
      {query.data && (
        <Paper>
          {query.data.results.length === 0 ? (
            <Typography color="text.secondary" sx={{ p: 4, textAlign: "center" }}>
              No {kind.title.toLowerCase()} match.
            </Typography>
          ) : (
            <TableContainer>
              <Table size="small" aria-label={kind.title}>
                <TableHead>
                  <TableRow>
                    <TableCell>Code</TableCell>
                    <TableCell>Name</TableCell>
                    <TableCell>Country</TableCell>
                    <TableCell>Also</TableCell>
                    <TableCell>Status</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {query.data.results.map((p) => (
                    <TableRow key={p.id} hover>
                      <TableCell>
                        <Link component={RouterLink} to={`/masters/parties/${p.id}`} fontWeight={600} underline="hover">
                          {p.code}
                        </Link>
                      </TableCell>
                      <TableCell>
                        {p.name}
                        {p.ai_generated && (
                          <Tooltip title="Drafted by AI from a document">
                            <AutoAwesomeOutlined fontSize="inherit" color="secondary" sx={{ ml: 0.5, verticalAlign: "middle" }} />
                          </Tooltip>
                        )}
                      </TableCell>
                      <TableCell>{p.country_name}</TableCell>
                      <TableCell>
                        <Typography variant="body2" color="text.secondary">
                          {p.roles
                            .filter((r) => r !== kind.role)
                            .map((r) => ROLE_LABELS[r])
                            .join(", ")}
                        </Typography>
                      </TableCell>
                      <TableCell>
                        <PartyStatusChip status={p.status} />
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
      {creating && (
        <PartyFormDialog
          open
          role={kind.role}
          onClose={() => setCreating(false)}
          onSaved={(party) => void navigate(`/masters/parties/${party.id}`)}
        />
      )}
    </Stack>
  );
}
