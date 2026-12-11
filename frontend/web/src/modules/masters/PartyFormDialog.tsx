import {
  Alert,
  AlertTitle,
  Autocomplete,
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  Grid,
  Link,
  MenuItem,
  Stack,
  Switch,
  TextField,
} from "@mui/material";
import { useContext, useEffect, useMemo, useState } from "react";
import { Link as RouterLink } from "react-router";

import { ApiProblem } from "@/shared/api/problem";
import { CompanyContext } from "@/shared/hooks/companyContext";

import { type PartyInput, useCountries, useCreateParty, useCurrencies, useParties, useSimilarParties, useUpdateParty } from "./api";
import { FormProblem } from "./components/FormProblem";
import { fieldError } from "./components/fieldError";
import { ROLE_LABELS, ROLES, TAX_ID_KINDS, humanize } from "./format";
import type { PartyDetail, PartyRole } from "./types";

const LABELS: Record<string, string> = {
  code: "Code",
  name: "Name",
  roles: "Roles",
  country_code: "Country",
  business_scope: "Scope",
  tax_ids: "Tax ids",
  default_currency: "Currency",
  parent_party_id: "Owner",
  company_ids: "Companies",
};

function emptyInput(role: PartyRole): PartyInput {
  return {
    code: "",
    name: "",
    roles: [role],
    country_code: "",
    short_name: "",
    business_scope: "INTERNATIONAL",
    tax_ids: {},
    default_currency: "USD",
    parent_party_id: null,
    is_related_party: false,
    website: "",
    notes: "",
  };
}

function fromParty(party: PartyDetail): PartyInput {
  return {
    code: party.code,
    name: party.name,
    roles: party.roles,
    country_code: party.country_code,
    short_name: party.short_name,
    business_scope: party.business_scope,
    tax_ids: party.tax_ids,
    default_currency: party.default_currency,
    parent_party_id: party.parent_party?.id ?? null,
    is_related_party: party.is_related_party,
    website: party.website,
    notes: party.notes,
    company_ids: party.companies.map((c) => c.id),
  };
}

function useDebounced(value: string, ms = 400): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), ms);
    return () => window.clearTimeout(timer);
  }, [value, ms]);
  return debounced;
}

/**
 * Create a party (as a draft) or change one. Mount it only while open: its state starts fresh.
 * Shows possible duplicates while the name is typed;
 * when the server still finds one, the user must confirm it is a different company.
 */
export function PartyFormDialog({
  open,
  onClose,
  onSaved,
  role,
  party,
}: {
  open: boolean;
  onClose: () => void;
  onSaved: (party: PartyDetail) => void;
  role: PartyRole;
  party?: PartyDetail;
}) {
  const [input, setInput] = useState<PartyInput>(() => (party ? fromParty(party) : emptyInput(role)));
  const [taxKind, setTaxKind] = useState<string>(() => Object.keys(party?.tax_ids ?? {})[0] ?? "BIN");
  const [confirm, setConfirm] = useState(false);
  const countries = useCountries();
  const currencies = useCurrencies(true);
  const owners = useParties({ role: "CUSTOMER", status: "ACTIVE", search: "" }, 1, open && input.roles.includes("BRAND"));
  const companyState = useContext(CompanyContext);
  const create = useCreateParty();
  const update = useUpdateParty(party?.id ?? "");
  const mutation = party ? update : create;
  const debouncedName = useDebounced(input.name);
  const similar = useSimilarParties(debouncedName, party?.id ?? "");

  const set = <K extends keyof PartyInput>(key: K, value: PartyInput[K]) => setInput((cur) => ({ ...cur, [key]: value }));
  const isDraft = !party || party.status === "DRAFT";
  const isBrand = input.roles.includes("BRAND");
  const duplicateRefused = mutation.error instanceof ApiProblem && mutation.error.code === "party_possible_duplicate";
  const country = useMemo(
    () => (countries.data ?? []).find((c) => c.code === input.country_code) ?? null,
    [countries.data, input.country_code],
  );
  const taxValue = input.tax_ids[taxKind] ?? "";

  const save = () => {
    const body: PartyInput = {
      ...input,
      tax_ids: Object.fromEntries(Object.entries(input.tax_ids).filter(([, v]) => v.trim())),
      confirm_not_duplicate: confirm,
    };
    const onSuccess = (saved: PartyDetail) => {
      onSaved(saved);
      onClose();
    };
    if (party) {
      const { code, ...rest } = body;
      update.mutate({ ...rest, ...(isDraft ? { code } : {}), row_version: party.row_version }, { onSuccess });
    } else {
      create.mutate(body, { onSuccess });
    }
  };

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="md">
      <DialogTitle>{party ? `Change ${party.code}` : `New ${ROLE_LABELS[role].toLowerCase()}`}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <Grid container spacing={2}>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField
                label="Code"
                required
                fullWidth
                value={input.code}
                disabled={!isDraft}
                onChange={(e) => set("code", e.target.value.toUpperCase())}
                slotProps={{ htmlInput: { maxLength: 8 } }}
                error={Boolean(fieldError(mutation.error, "code"))}
                helperText={fieldError(mutation.error, "code") ?? (isDraft ? "2–8 letters or digits; never changes" : "Fixed after approval")}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 9 }}>
              <TextField
                label="Name"
                required
                fullWidth
                value={input.name}
                onChange={(e) => {
                  set("name", e.target.value);
                  setConfirm(false);
                }}
                error={Boolean(fieldError(mutation.error, "name"))}
                helperText={fieldError(mutation.error, "name") ?? "Legal company name, not an address"}
              />
            </Grid>
          </Grid>

          {(similar.data?.length ?? 0) > 0 && (
            <Alert severity="warning">
              <AlertTitle>Possible duplicates</AlertTitle>
              {similar.data!.map((m) => (
                <div key={m.id}>
                  <Link component={RouterLink} to={`/masters/parties/${m.id}`} target="_blank" rel="noopener">
                    {m.code} — {m.name}
                  </Link>{" "}
                  ({humanize(m.status)}, {m.reason === "TAX_ID" ? "same tax id" : `${Math.round(m.score * 100)}% similar`})
                </div>
              ))}
            </Alert>
          )}

          <Grid container spacing={2}>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField
                label="Short name"
                fullWidth
                value={input.short_name}
                onChange={(e) => set("short_name", e.target.value)}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <Autocomplete
                options={countries.data ?? []}
                value={country}
                getOptionLabel={(c) => `${c.name} (${c.code})`}
                isOptionEqualToValue={(a, b) => a.code === b.code}
                onChange={(_, value) => {
                  set("country_code", value?.code ?? "");
                  if (value?.code !== "BD") set("business_scope", "INTERNATIONAL");
                }}
                renderInput={(params) => (
                  <TextField
                    {...params}
                    label="Country"
                    required
                    error={Boolean(fieldError(mutation.error, "country_code"))}
                    helperText={fieldError(mutation.error, "country_code")}
                  />
                )}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                select
                label="Scope"
                fullWidth
                value={input.business_scope}
                onChange={(e) => set("business_scope", e.target.value as PartyInput["business_scope"])}
                helperText="Domestic only for Bangladesh"
              >
                <MenuItem value="INTERNATIONAL">International</MenuItem>
                <MenuItem value="DOMESTIC" disabled={input.country_code !== "BD"}>
                  Domestic
                </MenuItem>
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                select
                label="Currency"
                fullWidth
                value={input.default_currency ?? ""}
                onChange={(e) => set("default_currency", e.target.value || null)}
                error={Boolean(fieldError(mutation.error, "default_currency"))}
                helperText={fieldError(mutation.error, "default_currency")}
              >
                <MenuItem value="">None</MenuItem>
                {(currencies.data ?? []).map((c) => (
                  <MenuItem key={c.code} value={c.code}>
                    {c.code} — {c.name}
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
            <Grid size={{ xs: 4, sm: 1.5 }}>
              <TextField select label="Tax id" fullWidth value={taxKind} onChange={(e) => setTaxKind(e.target.value)}>
                {TAX_ID_KINDS.map((k) => (
                  <MenuItem key={k} value={k}>
                    {k}
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
            <Grid size={{ xs: 8, sm: 2.5 }}>
              <TextField
                label={`${taxKind} number`}
                fullWidth
                value={taxValue}
                onChange={(e) => set("tax_ids", { ...input.tax_ids, [taxKind]: e.target.value })}
                error={Boolean(fieldError(mutation.error, "tax_ids"))}
                helperText={fieldError(mutation.error, "tax_ids")}
              />
            </Grid>
          </Grid>

          <Autocomplete
            multiple
            options={ROLES}
            value={input.roles}
            getOptionLabel={(r) => ROLE_LABELS[r]}
            onChange={(_, value) => set("roles", value)}
            renderInput={(params) => (
              <TextField
                {...params}
                label="Roles"
                helperText={fieldError(mutation.error, "roles") ?? "One company can be buyer, brand and end customer at once"}
                error={Boolean(fieldError(mutation.error, "roles"))}
              />
            )}
          />

          {isBrand && (
            <TextField
              select
              label="Brand owner"
              required
              fullWidth
              value={input.parent_party_id ?? ""}
              onChange={(e) => set("parent_party_id", e.target.value || null)}
              error={Boolean(fieldError(mutation.error, "parent_party_id"))}
              helperText={fieldError(mutation.error, "parent_party_id") ?? "The active buyer that owns the brand"}
            >
              {(owners.data?.results ?? []).map((o) => (
                <MenuItem key={o.id} value={o.id}>
                  {o.code} — {o.name}
                </MenuItem>
              ))}
            </TextField>
          )}

          {companyState && companyState.companies.length > 1 && (
            <Autocomplete
              multiple
              options={companyState.companies.map((c) => c.id)}
              value={input.company_ids ?? []}
              getOptionLabel={(id) => companyState.companies.find((c) => c.id === id)?.legal_name ?? id}
              onChange={(_, value) => set("company_ids", value)}
              renderInput={(params) => <TextField {...params} label="Companies dealing with this party" />}
            />
          )}

          <Grid container spacing={2}>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField label="Website" fullWidth value={input.website} onChange={(e) => set("website", e.target.value)} />
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <FormControlLabel
                control={<Switch checked={input.is_related_party} onChange={(_, v) => set("is_related_party", v)} />}
                label="Related party (sister concern)"
              />
            </Grid>
          </Grid>
          <TextField
            label="Notes"
            fullWidth
            multiline
            minRows={2}
            value={input.notes}
            onChange={(e) => set("notes", e.target.value)}
            slotProps={{ htmlInput: { maxLength: 1000 } }}
          />

          <FormProblem error={mutation.error} labels={LABELS} />
          {duplicateRefused && (
            <FormControlLabel
              control={<Checkbox checked={confirm} onChange={(_, v) => setConfirm(v)} />}
              label="I checked: this is a different company"
            />
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          onClick={save}
          disabled={mutation.isPending || !input.code || !input.name.trim() || !input.country_code || input.roles.length === 0}
        >
          {party ? "Save" : "Create draft"}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
