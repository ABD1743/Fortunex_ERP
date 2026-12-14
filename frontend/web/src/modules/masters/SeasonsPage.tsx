import AddOutlined from "@mui/icons-material/AddOutlined";
import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  Grid,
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
import { Link as RouterLink } from "react-router";

import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useAccess } from "@/shared/hooks/access";

import { type SeasonFilters, type SeasonInput, useParties, useSaveSeason, useSeasons } from "./api";
import { FormProblem } from "./components/FormProblem";
import { fieldError } from "@/shared/api/fieldError";
import { SEASON_TYPES, formatDate, humanize } from "./format";
import type { Season } from "./types";

const PAGE_SIZE = 50;
const THIS_YEAR = new Date().getFullYear();

/** Seasons, including buyers' own calendars (S1-26, C3A-25, HO25 …). */
export function SeasonsPage() {
  const [year, setYear] = useState("");
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Season | "new" | null>(null);
  const mayEdit = useAccess().can("masters.edit_seasons");
  const filters: SeasonFilters = { year, search: debounced };
  const query = useSeasons(filters, page);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebounced(search);
      setPage(1);
    }, 400);
    return () => window.clearTimeout(timer);
  }, [search]);

  return (
    <Stack spacing={2}>
      <Stack direction="row" alignItems="center" justifyContent="space-between">
        <Typography variant="h1">Seasons</Typography>
        {mayEdit && (
          <Button variant="contained" startIcon={<AddOutlined />} onClick={() => setEditing("new")}>
            New season
          </Button>
        )}
      </Stack>
      <Paper sx={{ p: 2 }}>
        <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
          <TextField label="Search" placeholder="Code or name" value={search} onChange={(e) => setSearch(e.target.value)} />
          <TextField
            select
            label="Year"
            value={year}
            onChange={(e) => {
              setYear(e.target.value);
              setPage(1);
            }}
            sx={{ minWidth: 160 }}
          >
            <MenuItem value="">All years</MenuItem>
            {[THIS_YEAR + 2, THIS_YEAR + 1, THIS_YEAR, THIS_YEAR - 1, THIS_YEAR - 2].map((y) => (
              <MenuItem key={y} value={String(y)}>
                {y}
              </MenuItem>
            ))}
          </TextField>
        </Stack>
      </Paper>
      <ProblemAlert error={query.error} />
      {query.isLoading && <Skeleton variant="rounded" height={200} />}
      {query.data && (
        <Paper>
          {query.data.results.length === 0 ? (
            <Typography color="text.secondary" sx={{ p: 4, textAlign: "center" }}>
              No seasons match.
            </Typography>
          ) : (
            <TableContainer>
              <Table size="small" aria-label="Seasons">
                <TableHead>
                  <TableRow>
                    <TableCell>Code</TableCell>
                    <TableCell>Name</TableCell>
                    <TableCell>Type</TableCell>
                    <TableCell>Year</TableCell>
                    <TableCell>Buyer calendar</TableCell>
                    <TableCell>Period</TableCell>
                    <TableCell>Status</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {query.data.results.map((s) => (
                    <TableRow key={s.id} hover>
                      <TableCell>
                        {mayEdit ? (
                          <Link component="button" fontWeight={600} underline="hover" onClick={() => setEditing(s)}>
                            {s.code}
                          </Link>
                        ) : (
                          <b>{s.code}</b>
                        )}
                      </TableCell>
                      <TableCell>{s.name}</TableCell>
                      <TableCell>{humanize(s.season_type)}</TableCell>
                      <TableCell>{s.year}</TableCell>
                      <TableCell>
                        {s.buyer ? (
                          <Link component={RouterLink} to={`/masters/parties/${s.buyer.id}`}>
                            {s.buyer.code}
                          </Link>
                        ) : (
                          "General"
                        )}
                      </TableCell>
                      <TableCell>
                        {s.start_date || s.end_date ? `${formatDate(s.start_date)} – ${formatDate(s.end_date)}` : "—"}
                      </TableCell>
                      <TableCell>{s.is_active ? "Open" : "Closed"}</TableCell>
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
      {editing && <SeasonDialog season={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
    </Stack>
  );
}

function SeasonDialog({ season, onClose }: { season?: Season; onClose: () => void }) {
  const save = useSaveSeason(season?.id ?? null);
  const buyers = useParties({ role: "CUSTOMER", status: "ACTIVE", search: "" }, 1);
  const [input, setInput] = useState<SeasonInput>({
    code: season?.code ?? "",
    name: season?.name ?? "",
    season_type: season?.season_type ?? "SPRING",
    year: season?.year ?? THIS_YEAR,
    buyer_id: season?.buyer?.id ?? null,
    start_date: season?.start_date ?? null,
    end_date: season?.end_date ?? null,
    sequence: season?.sequence ?? 0,
    is_active: season?.is_active ?? true,
  });
  const set = <K extends keyof SeasonInput>(key: K, value: SeasonInput[K]) => setInput((cur) => ({ ...cur, [key]: value }));
  const buyerOptions = buyers.data?.results ?? [];
  const keepsInactiveBuyer = season?.buyer && !buyerOptions.some((b) => b.id === season.buyer!.id);

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{season ? `Change ${season.code}` : "New season"}</DialogTitle>
      <DialogContent>
        <Grid container spacing={2} sx={{ pt: 1 }}>
          <Grid size={{ xs: 12, sm: 5 }}>
            <TextField
              label="Code"
              required
              fullWidth
              value={input.code}
              onChange={(e) => set("code", e.target.value.toUpperCase())}
              slotProps={{ htmlInput: { maxLength: 20 } }}
              error={Boolean(fieldError(save.error, "code"))}
              helperText={fieldError(save.error, "code") ?? "e.g. S1-26, C3A-25, FALL-2026"}
            />
          </Grid>
          <Grid size={{ xs: 12, sm: 7 }}>
            <TextField label="Name" required fullWidth value={input.name} onChange={(e) => set("name", e.target.value)} />
          </Grid>
          <Grid size={{ xs: 12, sm: 5 }}>
            <TextField
              select
              label="Type"
              fullWidth
              value={input.season_type}
              onChange={(e) => set("season_type", e.target.value)}
            >
              {SEASON_TYPES.map((t) => (
                <MenuItem key={t} value={t}>
                  {humanize(t)}
                </MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, sm: 4 }}>
            <TextField
              label="Year"
              type="number"
              fullWidth
              value={input.year}
              onChange={(e) => set("year", Number(e.target.value))}
              error={Boolean(fieldError(save.error, "year"))}
              helperText={fieldError(save.error, "year")}
            />
          </Grid>
          <Grid size={{ xs: 6, sm: 3 }}>
            <TextField
              label="Order"
              type="number"
              fullWidth
              value={input.sequence}
              onChange={(e) => set("sequence", Number(e.target.value))}
            />
          </Grid>
          <Grid size={12}>
            <TextField
              select
              label="Buyer calendar"
              fullWidth
              value={input.buyer_id ?? ""}
              onChange={(e) => set("buyer_id", e.target.value || null)}
              error={Boolean(fieldError(save.error, "buyer_id"))}
              helperText={fieldError(save.error, "buyer_id") ?? "Leave empty for a general season"}
            >
              <MenuItem value="">General season</MenuItem>
              {keepsInactiveBuyer && <MenuItem value={season!.buyer!.id}>{season!.buyer!.code}</MenuItem>}
              {buyerOptions.map((b) => (
                <MenuItem key={b.id} value={b.id}>
                  {b.code} — {b.name}
                </MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField
              label="Starts"
              type="date"
              fullWidth
              value={input.start_date ?? ""}
              onChange={(e) => set("start_date", e.target.value || null)}
              slotProps={{ inputLabel: { shrink: true } }}
            />
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField
              label="Ends"
              type="date"
              fullWidth
              value={input.end_date ?? ""}
              onChange={(e) => set("end_date", e.target.value || null)}
              slotProps={{ inputLabel: { shrink: true } }}
              error={Boolean(fieldError(save.error, "end_date"))}
              helperText={fieldError(save.error, "end_date")}
            />
          </Grid>
          <Grid size={12}>
            <FormControlLabel
              control={<Switch checked={input.is_active} onChange={(_, v) => set("is_active", v)} />}
              label="Open for new orders"
            />
          </Grid>
          <Grid size={12}>
            <FormProblem error={save.error} />
          </Grid>
        </Grid>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          disabled={save.isPending || !input.code || !input.name.trim()}
          onClick={() =>
            save.mutate(season ? { ...input, row_version: season.row_version } : input, { onSuccess: onClose })
          }
        >
          Save
        </Button>
      </DialogActions>
    </Dialog>
  );
}
