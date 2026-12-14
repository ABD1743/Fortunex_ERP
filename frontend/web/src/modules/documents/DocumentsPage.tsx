import UploadFileOutlined from "@mui/icons-material/UploadFileOutlined";
import {
  Box,
  Button,
  Chip,
  FormControlLabel,
  Link,
  MenuItem,
  Paper,
  Skeleton,
  Stack,
  Switch,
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
import { useEffect, useState } from "react";
import { Link as RouterLink, useSearchParams } from "react-router";

import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useAccess, useTeamChoices } from "@/shared/hooks/access";

import { type DocumentFilters, useDocuments, useDocumentTypes } from "./api";
import { StatusChip } from "./components/StatusChip";
import { formatBytes, formatDateTime, referenceLabel } from "./format";

const PAGE_SIZE = 50; // server page size (StandardPagination)

/** The documents the person may see in the active company, by type, team, reference and state. */
export function DocumentsPage() {
  const [params, setParams] = useSearchParams();
  const types = useDocumentTypes();
  const { can } = useAccess();
  const { choices } = useTeamChoices("documents.view");
  const [search, setSearch] = useState(params.get("search") ?? "");
  const [page, setPage] = useState(1);
  const filters: DocumentFilters = {
    docType: params.get("type") ?? "",
    search: params.get("search") ?? "",
    team: params.get("team") ?? "",
    needsReview: params.get("review") === "1",
    status: params.get("archived") === "1" ? "ARCHIVED" : "ACTIVE",
  };
  const query = useDocuments(filters, page);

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
        <Typography variant="h1">Documents</Typography>
        {can("documents.upload") && (
          <Button component={RouterLink} to="/documents/upload" variant="contained" startIcon={<UploadFileOutlined />}>
            Upload
          </Button>
        )}
      </Stack>
      <Paper sx={{ p: 2 }}>
        <Stack
          direction={{ xs: "column", md: "row" }}
          spacing={2}
          useFlexGap
          alignItems={{ md: "center" }}
          sx={{ flexWrap: { md: "wrap" } }}
        >
          <TextField
            label="Search"
            placeholder="Title, file name, PO, invoice, style…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            sx={{ minWidth: 280 }}
          />
          <TextField
            select
            label="Type"
            value={filters.docType}
            onChange={(event) => setParam("type", event.target.value)}
            sx={{ minWidth: 220 }}
          >
            <MenuItem value="">All types</MenuItem>
            <MenuItem value="NONE">Not typed yet</MenuItem>
            {(types.data ?? []).map((t) => (
              <MenuItem key={t.code} value={t.code}>
                {t.name}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            select
            label="Team"
            value={filters.team}
            onChange={(event) => setParam("team", event.target.value)}
            sx={{ minWidth: 180 }}
          >
            <MenuItem value="">All teams</MenuItem>
            <MenuItem value="NONE">No team yet</MenuItem>
            {choices.map((t) => (
              <MenuItem key={t.id} value={t.id}>
                {t.name}
              </MenuItem>
            ))}
          </TextField>
          <FormControlLabel
            control={
              <Switch checked={filters.needsReview} onChange={(_, checked) => setParam("review", checked ? "1" : "")} />
            }
            label="Needs review"
          />
          <FormControlLabel
            control={
              <Switch
                checked={filters.status === "ARCHIVED"}
                onChange={(_, checked) => setParam("archived", checked ? "1" : "")}
              />
            }
            label="Archived"
          />
        </Stack>
      </Paper>
      <ProblemAlert error={query.error} />
      {query.isLoading && <Skeleton variant="rounded" height={240} />}
      {query.data && (
        <Paper>
          {query.data.results.length === 0 ? (
            <Typography color="text.secondary" sx={{ p: 4, textAlign: "center" }}>
              No documents match.
            </Typography>
          ) : (
            <TableContainer>
              <Table size="small" aria-label="Documents">
                <TableHead>
                  <TableRow>
                    <TableCell>Document</TableCell>
                    <TableCell>Type</TableCell>
                    <TableCell>Team</TableCell>
                    <TableCell>References</TableCell>
                    <TableCell>Status</TableCell>
                    <TableCell align="right">Versions</TableCell>
                    <TableCell>Received</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {query.data.results.map((d) => (
                    <TableRow key={d.id} hover>
                      <TableCell>
                        <Link component={RouterLink} to={`/documents/${d.id}`} fontWeight={600} underline="hover">
                          {d.title}
                        </Link>
                        {d.current_version && (
                          <Typography variant="body2" color="text.secondary">
                            {d.current_version.kind} · {formatBytes(d.current_version.size_bytes)}
                          </Typography>
                        )}
                      </TableCell>
                      <TableCell>{d.doc_type_name ?? <Typography color="text.secondary">Not typed</Typography>}</TableCell>
                      <TableCell>
                        {d.business_team?.name ?? <Typography color="text.secondary">No team yet</Typography>}
                      </TableCell>
                      <TableCell>
                        <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.5, maxWidth: 320 }}>
                          {d.references.slice(0, 3).map((r) => (
                            <Chip key={r} size="small" variant="outlined" label={referenceLabel(r)} />
                          ))}
                          {d.references.length > 3 && <Chip size="small" label={`+${d.references.length - 3}`} />}
                        </Box>
                      </TableCell>
                      <TableCell>{d.current_version && <StatusChip status={d.current_version.status} />}</TableCell>
                      <TableCell align="right">{d.version_count}</TableCell>
                      <TableCell>{formatDateTime(d.created_at)}</TableCell>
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
