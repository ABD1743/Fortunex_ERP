import AddOutlined from "@mui/icons-material/AddOutlined";
import DeleteOutline from "@mui/icons-material/DeleteOutline";
import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Grid,
  IconButton,
  MenuItem,
  Paper,
  Skeleton,
  Stack,
  Switch,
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

import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useAccess } from "@/shared/hooks/access";

import { type RateInput, useAddRate, useCurrencies, useDeleteRate, useExchangeRates, useUpdateCurrency } from "./api";
import { FormProblem } from "./components/FormProblem";
import { fieldError } from "@/shared/api/fieldError";
import { RATE_TYPES, formatDate, humanize } from "./format";

const PAGE_SIZE = 50;

/** ISO currencies (switch on the ones in use) and the group's exchange rates. */
export function CurrenciesPage() {
  const [tab, setTab] = useState<"currencies" | "rates">("currencies");
  return (
    <Stack spacing={2}>
      <Typography variant="h1">Currencies</Typography>
      <Tabs value={tab} onChange={(_, value) => setTab(value as typeof tab)}>
        <Tab value="currencies" label="Currencies" />
        <Tab value="rates" label="Exchange rates" />
      </Tabs>
      {tab === "currencies" ? <CurrencyTable /> : <RateTable />}
    </Stack>
  );
}

function CurrencyTable() {
  const query = useCurrencies(false);
  const update = useUpdateCurrency();
  const mayEdit = useAccess().can("masters.manage_currencies");
  if (query.isLoading) return <Skeleton variant="rounded" height={240} />;
  return (
    <Stack spacing={2}>
      <ProblemAlert error={query.error ?? update.error} />
      {query.data && (
        <Paper>
          <TableContainer>
            <Table size="small" aria-label="Currencies">
              <TableHead>
                <TableRow>
                  <TableCell>Code</TableCell>
                  <TableCell>Name</TableCell>
                  <TableCell>Symbol</TableCell>
                  <TableCell align="right">Decimals</TableCell>
                  <TableCell>In use</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {query.data.map((c) => (
                  <TableRow key={c.code} hover>
                    <TableCell sx={{ fontWeight: 600 }}>{c.code}</TableCell>
                    <TableCell>{c.name}</TableCell>
                    <TableCell>{c.symbol}</TableCell>
                    <TableCell align="right">{c.minor_units}</TableCell>
                    <TableCell>
                      <Switch
                        size="small"
                        checked={c.is_active}
                        disabled={!mayEdit || update.isPending}
                        slotProps={{ input: { "aria-label": `${c.code} in use` } }}
                        onChange={(_, checked) =>
                          update.mutate({ code: c.code, row_version: c.row_version, is_active: checked })
                        }
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        </Paper>
      )}
    </Stack>
  );
}

function RateTable() {
  const [currency, setCurrency] = useState("");
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const currencies = useCurrencies(true);
  const query = useExchangeRates(currency, page);
  const remove = useDeleteRate();
  const mayEdit = useAccess().can("masters.manage_currencies");
  return (
    <Stack spacing={2}>
      <Stack direction="row" spacing={2} alignItems="center" justifyContent="space-between">
        <TextField
          select
          label="Currency"
          value={currency}
          onChange={(e) => {
            setCurrency(e.target.value);
            setPage(1);
          }}
          sx={{ minWidth: 200 }}
        >
          <MenuItem value="">All</MenuItem>
          {(currencies.data ?? []).map((c) => (
            <MenuItem key={c.code} value={c.code}>
              {c.code}
            </MenuItem>
          ))}
        </TextField>
        {mayEdit && (
          <Button variant="contained" startIcon={<AddOutlined />} onClick={() => setAdding(true)}>
            New rate
          </Button>
        )}
      </Stack>
      <ProblemAlert error={query.error ?? remove.error} />
      {query.isLoading && <Skeleton variant="rounded" height={200} />}
      {query.data && (
        <Paper>
          {query.data.results.length === 0 ? (
            <Typography color="text.secondary" sx={{ p: 4, textAlign: "center" }}>
              No exchange rates yet.
            </Typography>
          ) : (
            <TableContainer>
              <Table size="small" aria-label="Exchange rates">
                <TableHead>
                  <TableRow>
                    <TableCell>Date</TableCell>
                    <TableCell>Pair</TableCell>
                    <TableCell>Type</TableCell>
                    <TableCell align="right">Rate</TableCell>
                    <TableCell>Source</TableCell>
                    <TableCell />
                  </TableRow>
                </TableHead>
                <TableBody>
                  {query.data.results.map((r) => (
                    <TableRow key={r.id} hover>
                      <TableCell>{formatDate(r.rate_date)}</TableCell>
                      <TableCell>
                        {r.from_currency} → {r.to_currency}
                      </TableCell>
                      <TableCell>{humanize(r.rate_type)}</TableCell>
                      <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                        {Number(r.rate).toLocaleString("en-US", { maximumFractionDigits: 8 })}
                      </TableCell>
                      <TableCell>{r.source || "—"}</TableCell>
                      <TableCell align="right">
                        {mayEdit && (
                          <IconButton
                            size="small"
                            aria-label={`Delete rate ${r.from_currency}/${r.to_currency} ${r.rate_date}`}
                            disabled={remove.isPending}
                            onClick={() => remove.mutate(r.id)}
                          >
                            <DeleteOutline fontSize="small" />
                          </IconButton>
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
      {adding && <RateDialog codes={(currencies.data ?? []).map((c) => c.code)} onClose={() => setAdding(false)} />}
    </Stack>
  );
}

function RateDialog({ codes, onClose }: { codes: string[]; onClose: () => void }) {
  const add = useAddRate();
  const [input, setInput] = useState<RateInput>({
    from_currency: "USD",
    to_currency: "BDT",
    rate_date: new Date().toISOString().slice(0, 10),
    rate_type: "SPOT",
    rate: "",
    source: "",
  });
  const set = (key: keyof RateInput, value: string) => setInput((cur) => ({ ...cur, [key]: value }));
  const currencyField = (key: "from_currency" | "to_currency", label: string) => (
    <TextField
      select
      label={label}
      fullWidth
      value={input[key]}
      onChange={(e) => set(key, e.target.value)}
      error={Boolean(fieldError(add.error, key))}
      helperText={fieldError(add.error, key)}
    >
      {codes.map((c) => (
        <MenuItem key={c} value={c}>
          {c}
        </MenuItem>
      ))}
    </TextField>
  );
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>New exchange rate</DialogTitle>
      <DialogContent>
        <Grid container spacing={2} sx={{ pt: 1 }}>
          <Grid size={6}>{currencyField("from_currency", "1 unit of")}</Grid>
          <Grid size={6}>{currencyField("to_currency", "Equals, in")}</Grid>
          <Grid size={6}>
            <TextField
              label="Rate"
              required
              fullWidth
              value={input.rate}
              onChange={(e) => set("rate", e.target.value.replace(/,/g, ""))}
              slotProps={{ htmlInput: { inputMode: "decimal" } }}
              error={Boolean(fieldError(add.error, "rate"))}
              helperText={fieldError(add.error, "rate")}
            />
          </Grid>
          <Grid size={6}>
            <TextField
              label="Date"
              type="date"
              fullWidth
              value={input.rate_date}
              onChange={(e) => set("rate_date", e.target.value)}
              slotProps={{ inputLabel: { shrink: true } }}
            />
          </Grid>
          <Grid size={6}>
            <TextField select label="Type" fullWidth value={input.rate_type} onChange={(e) => set("rate_type", e.target.value)}>
              {RATE_TYPES.map((t) => (
                <MenuItem key={t} value={t}>
                  {humanize(t)}
                </MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid size={6}>
            <TextField
              label="Source"
              placeholder="e.g. Bangladesh Bank"
              fullWidth
              value={input.source}
              onChange={(e) => set("source", e.target.value)}
            />
          </Grid>
          <Grid size={12}>
            <FormProblem error={add.error} />
          </Grid>
        </Grid>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          disabled={add.isPending || !input.rate || Number.isNaN(Number(input.rate))}
          onClick={() => add.mutate(input, { onSuccess: onClose })}
        >
          Save
        </Button>
      </DialogActions>
    </Dialog>
  );
}
