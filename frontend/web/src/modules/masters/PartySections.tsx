import AddOutlined from "@mui/icons-material/AddOutlined";
import DeleteOutline from "@mui/icons-material/DeleteOutline";
import EditOutlined from "@mui/icons-material/EditOutlined";
import {
  Autocomplete,
  Button,
  Checkbox,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  Grid,
  IconButton,
  MenuItem,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { type ReactNode, useState } from "react";

import { useCountries, usePartyChild, useSaveProfile } from "./api";
import { FormProblem } from "./components/FormProblem";
import { fieldError } from "@/shared/api/fieldError";
import { ADDRESS_TYPES, CAPABILITIES, CERTIFICATIONS, MATERIAL_CATEGORIES, formatDate, formatNumber, humanize } from "./format";
import type { Address, Certification, Contact, FactoryProfile, PartyDetail, SupplierProfile } from "./types";

/** A titled card with an optional "Add" button, used for every section of the party record. */
export function Section({
  title,
  onAdd,
  addLabel,
  children,
}: {
  title: string;
  onAdd?: () => void;
  addLabel?: string;
  children: ReactNode;
}) {
  return (
    <Paper sx={{ p: 2 }}>
      <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
        <Typography variant="h2">{title}</Typography>
        {onAdd && (
          <Button size="small" startIcon={<AddOutlined />} onClick={onAdd}>
            {addLabel ?? "Add"}
          </Button>
        )}
      </Stack>
      {children}
    </Paper>
  );
}

function Empty({ text }: { text: string }) {
  return (
    <Typography color="text.secondary" variant="body2" sx={{ py: 1 }}>
      {text}
    </Typography>
  );
}

function RowActions({ label, onEdit, onDelete }: { label: string; onEdit?: () => void; onDelete?: () => void }) {
  if (!onEdit && !onDelete) return null;
  return (
    <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
      {onEdit && (
        <IconButton size="small" aria-label={`Change ${label}`} onClick={onEdit}>
          <EditOutlined fontSize="small" />
        </IconButton>
      )}
      {onDelete && (
        <IconButton size="small" aria-label={`Remove ${label}`} onClick={onDelete}>
          <DeleteOutline fontSize="small" />
        </IconButton>
      )}
    </TableCell>
  );
}

type Values = Record<string, string | boolean>;

/** One small form dialog for an address, contact or certificate. */
function ItemDialog({
  title,
  initial,
  error,
  pending,
  onClose,
  onSave,
  render,
}: {
  title: string;
  initial: Values;
  error: unknown;
  pending: boolean;
  onClose: () => void;
  onSave: (values: Values) => void;
  render: (values: Values, set: (key: string, value: string | boolean) => void) => ReactNode;
}) {
  const [values, setValues] = useState<Values>(initial);
  const set = (key: string, value: string | boolean) => setValues((cur) => ({ ...cur, [key]: value }));
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{title}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          {render(values, set)}
          <FormProblem error={error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={pending} onClick={() => onSave(values)}>
          Save
        </Button>
      </DialogActions>
    </Dialog>
  );
}

function text(values: Values, key: string): string {
  const value = values[key];
  return typeof value === "string" ? value : "";
}

// --- addresses -------------------------------------------------------------------------------------
export function AddressSection({ party, editable }: { party: PartyDetail; editable: boolean }) {
  const mutation = usePartyChild<Address>(party.id, "addresses");
  const countries = useCountries();
  const [editing, setEditing] = useState<Address | "new" | null>(null);
  const current = editing === "new" ? undefined : (editing ?? undefined);
  const close = () => {
    setEditing(null);
    mutation.reset();
  };
  return (
    <Section title="Address book" onAdd={editable ? () => setEditing("new") : undefined} addLabel="Add address">
      {party.addresses.length === 0 ? (
        <Empty text="No addresses yet." />
      ) : (
        <Table size="small" aria-label="Addresses">
          <TableHead>
            <TableRow>
              <TableCell>Type</TableCell>
              <TableCell>Address</TableCell>
              <TableCell>Country</TableCell>
              {editable && <TableCell />}
            </TableRow>
          </TableHead>
          <TableBody>
            {party.addresses.map((a) => (
              <TableRow key={a.id}>
                <TableCell>
                  {humanize(a.address_type)}
                  {a.is_default && <Chip size="small" label="Default" sx={{ ml: 1 }} />}
                  {a.label && (
                    <Typography variant="body2" color="text.secondary">
                      {a.label}
                    </Typography>
                  )}
                </TableCell>
                <TableCell>
                  {[a.line1, a.line2, [a.postal_code, a.city].filter(Boolean).join(" "), a.state].filter(Boolean).join(", ")}
                </TableCell>
                <TableCell>{a.country_code}</TableCell>
                {editable && (
                  <RowActions
                    label={`${humanize(a.address_type)} address ${a.city}`}
                    onEdit={() => setEditing(a)}
                    onDelete={() => mutation.mutate({ id: a.id, remove: true })}
                  />
                )}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      {editing && (
        <ItemDialog
          title={current ? "Change address" : "New address"}
          error={mutation.error}
          pending={mutation.isPending}
          onClose={close}
          initial={{
            address_type: current?.address_type ?? "BILLING",
            label: current?.label ?? "",
            line1: current?.line1 ?? "",
            line2: current?.line2 ?? "",
            city: current?.city ?? "",
            state: current?.state ?? "",
            postal_code: current?.postal_code ?? "",
            country_code: current?.country_code ?? party.country_code,
            is_default: current?.is_default ?? false,
          }}
          onSave={(values) =>
            mutation.mutate(
              { id: current?.id, body: { ...values, ...(current ? { row_version: current.row_version } : {}) } },
              { onSuccess: close },
            )
          }
          render={(v, set) => (
            <Grid container spacing={2}>
              <Grid size={{ xs: 12, sm: 6 }}>
                <TextField select label="Type" fullWidth value={text(v, "address_type")} onChange={(e) => set("address_type", e.target.value)}>
                  {ADDRESS_TYPES.map((t) => (
                    <MenuItem key={t} value={t}>
                      {humanize(t)}
                    </MenuItem>
                  ))}
                </TextField>
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <TextField label="Label" placeholder="e.g. DC 6094" fullWidth value={text(v, "label")} onChange={(e) => set("label", e.target.value)} />
              </Grid>
              <Grid size={12}>
                <TextField
                  label="Address line 1"
                  required
                  fullWidth
                  value={text(v, "line1")}
                  onChange={(e) => set("line1", e.target.value)}
                  error={Boolean(fieldError(mutation.error, "line1"))}
                  helperText={fieldError(mutation.error, "line1")}
                />
              </Grid>
              <Grid size={12}>
                <TextField label="Address line 2" fullWidth value={text(v, "line2")} onChange={(e) => set("line2", e.target.value)} />
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <TextField
                  label="City"
                  required
                  fullWidth
                  value={text(v, "city")}
                  onChange={(e) => set("city", e.target.value)}
                  error={Boolean(fieldError(mutation.error, "city"))}
                  helperText={fieldError(mutation.error, "city")}
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <TextField label="State / region" fullWidth value={text(v, "state")} onChange={(e) => set("state", e.target.value)} />
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <TextField label="Postal code" fullWidth value={text(v, "postal_code")} onChange={(e) => set("postal_code", e.target.value)} />
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <TextField select label="Country" fullWidth value={text(v, "country_code")} onChange={(e) => set("country_code", e.target.value)}>
                  {(countries.data ?? []).map((c) => (
                    <MenuItem key={c.code} value={c.code}>
                      {c.name}
                    </MenuItem>
                  ))}
                </TextField>
              </Grid>
              <Grid size={12}>
                <FormControlLabel
                  control={<Checkbox checked={v.is_default === true} onChange={(_, checked) => set("is_default", checked)} />}
                  label="Default address of this type"
                />
              </Grid>
            </Grid>
          )}
        />
      )}
    </Section>
  );
}

// --- contacts --------------------------------------------------------------------------------------
export function ContactSection({ party, editable }: { party: PartyDetail; editable: boolean }) {
  const mutation = usePartyChild<Contact>(party.id, "contacts");
  const [editing, setEditing] = useState<Contact | "new" | null>(null);
  const current = editing === "new" ? undefined : (editing ?? undefined);
  const close = () => {
    setEditing(null);
    mutation.reset();
  };
  return (
    <Section title="Contacts" onAdd={editable ? () => setEditing("new") : undefined} addLabel="Add contact">
      {party.contacts.length === 0 ? (
        <Empty text="No contacts yet." />
      ) : (
        <Table size="small" aria-label="Contacts">
          <TableHead>
            <TableRow>
              <TableCell>Name</TableCell>
              <TableCell>E-mail</TableCell>
              <TableCell>Phone</TableCell>
              <TableCell>Documents</TableCell>
              {editable && <TableCell />}
            </TableRow>
          </TableHead>
          <TableBody>
            {party.contacts.map((c) => (
              <TableRow key={c.id}>
                <TableCell>
                  {c.name}
                  {c.is_primary && <Chip size="small" label="Primary" sx={{ ml: 1 }} />}
                  {c.job_title && (
                    <Typography variant="body2" color="text.secondary">
                      {c.job_title}
                    </Typography>
                  )}
                </TableCell>
                <TableCell>{c.email || "—"}</TableCell>
                <TableCell>{c.phone || "—"}</TableCell>
                <TableCell>{c.receives_documents ? "Receives" : "—"}</TableCell>
                {editable && (
                  <RowActions
                    label={`contact ${c.name}`}
                    onEdit={() => setEditing(c)}
                    onDelete={() => mutation.mutate({ id: c.id, remove: true })}
                  />
                )}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      {editing && (
        <ItemDialog
          title={current ? "Change contact" : "New contact"}
          error={mutation.error}
          pending={mutation.isPending}
          onClose={close}
          initial={{
            name: current?.name ?? "",
            job_title: current?.job_title ?? "",
            email: current?.email ?? "",
            phone: current?.phone ?? "",
            receives_documents: current?.receives_documents ?? false,
            is_primary: current?.is_primary ?? false,
          }}
          onSave={(values) =>
            mutation.mutate(
              { id: current?.id, body: { ...values, ...(current ? { row_version: current.row_version } : {}) } },
              { onSuccess: close },
            )
          }
          render={(v, set) => (
            <>
              <TextField
                label="Name"
                required
                value={text(v, "name")}
                onChange={(e) => set("name", e.target.value)}
                error={Boolean(fieldError(mutation.error, "name"))}
                helperText={fieldError(mutation.error, "name")}
              />
              <TextField label="Job title" value={text(v, "job_title")} onChange={(e) => set("job_title", e.target.value)} />
              <TextField
                label="E-mail"
                type="email"
                value={text(v, "email")}
                onChange={(e) => set("email", e.target.value)}
                error={Boolean(fieldError(mutation.error, "email"))}
                helperText={fieldError(mutation.error, "email")}
              />
              <TextField
                label="Phone"
                value={text(v, "phone")}
                onChange={(e) => set("phone", e.target.value)}
                error={Boolean(fieldError(mutation.error, "phone"))}
                helperText={fieldError(mutation.error, "phone")}
              />
              <FormControlLabel
                control={<Checkbox checked={v.receives_documents === true} onChange={(_, c) => set("receives_documents", c)} />}
                label="Receives shipping and commercial documents"
              />
              <FormControlLabel
                control={<Checkbox checked={v.is_primary === true} onChange={(_, c) => set("is_primary", c)} />}
                label="Primary contact"
              />
            </>
          )}
        />
      )}
    </Section>
  );
}

// --- factory ---------------------------------------------------------------------------------------
function numberOrNull(value: string): number | null {
  const trimmed = value.replace(/,/g, "").trim();
  return trimmed === "" ? null : Number(trimmed);
}

export function FactoryProfileSection({ party, editable }: { party: PartyDetail; editable: boolean }) {
  const profile: FactoryProfile = party.factory_profile ?? {
    capabilities: [],
    monthly_capacity_pcs: null,
    sewing_lines: null,
    employee_count: null,
    notes: "",
    row_version: 1,
  };
  const save = useSaveProfile(party.id, "factory-profile");
  const [editing, setEditing] = useState(false);
  const [capabilities, setCapabilities] = useState<string[]>(profile.capabilities);
  const [capacity, setCapacity] = useState(String(profile.monthly_capacity_pcs ?? ""));
  const [lines, setLines] = useState(String(profile.sewing_lines ?? ""));
  const [employees, setEmployees] = useState(String(profile.employee_count ?? ""));
  const [notes, setNotes] = useState(profile.notes);

  if (!editing) {
    return (
      <Section title="Factory profile" onAdd={editable ? () => setEditing(true) : undefined} addLabel="Change">
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, md: 6 }}>
            <Typography variant="body2" color="text.secondary">
              Capabilities
            </Typography>
            <Stack direction="row" flexWrap="wrap" gap={0.5} sx={{ mt: 0.5 }}>
              {profile.capabilities.length === 0 ? "—" : profile.capabilities.map((c) => <Chip key={c} size="small" label={humanize(c)} />)}
            </Stack>
          </Grid>
          <Fact label="Monthly capacity (pcs)" value={formatNumber(profile.monthly_capacity_pcs)} />
          <Fact label="Sewing lines" value={formatNumber(profile.sewing_lines)} />
          <Fact label="Employees" value={formatNumber(profile.employee_count)} />
          {profile.notes && <Fact label="Notes" value={profile.notes} wide />}
        </Grid>
      </Section>
    );
  }
  return (
    <Section title="Factory profile">
      <Stack spacing={2}>
        <Autocomplete
          multiple
          options={[...CAPABILITIES]}
          value={capabilities}
          getOptionLabel={humanize}
          onChange={(_, value) => setCapabilities(value)}
          renderInput={(params) => <TextField {...params} label="Capabilities" />}
        />
        <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
          <TextField
            label="Monthly capacity (pcs)"
            value={capacity}
            onChange={(e) => setCapacity(e.target.value)}
            error={Boolean(fieldError(save.error, "monthly_capacity_pcs"))}
            helperText={fieldError(save.error, "monthly_capacity_pcs")}
          />
          <TextField label="Sewing lines" value={lines} onChange={(e) => setLines(e.target.value)} />
          <TextField label="Employees" value={employees} onChange={(e) => setEmployees(e.target.value)} />
        </Stack>
        <TextField label="Notes" multiline minRows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        <FormProblem error={save.error} />
        <Stack direction="row" spacing={1} justifyContent="flex-end">
          <Button onClick={() => setEditing(false)}>Cancel</Button>
          <Button
            variant="contained"
            disabled={save.isPending}
            onClick={() =>
              save.mutate(
                {
                  capabilities,
                  monthly_capacity_pcs: numberOrNull(capacity),
                  sewing_lines: numberOrNull(lines),
                  employee_count: numberOrNull(employees),
                  notes,
                },
                { onSuccess: () => setEditing(false) },
              )
            }
          >
            Save profile
          </Button>
        </Stack>
      </Stack>
    </Section>
  );
}

function Fact({ label, value, wide = false }: { label: string; value: ReactNode; wide?: boolean }) {
  return (
    <Grid size={wide ? 12 : { xs: 6, md: 2 }}>
      <Typography variant="body2" color="text.secondary">
        {label}
      </Typography>
      <Typography>{value}</Typography>
    </Grid>
  );
}

export function CertificationSection({ party, editable }: { party: PartyDetail; editable: boolean }) {
  const mutation = usePartyChild<Certification>(party.id, "certifications");
  const [editing, setEditing] = useState<Certification | "new" | null>(null);
  const current = editing === "new" ? undefined : (editing ?? undefined);
  const today = new Date().toISOString().slice(0, 10);
  const close = () => {
    setEditing(null);
    mutation.reset();
  };
  return (
    <Section title="Compliance certificates" onAdd={editable ? () => setEditing("new") : undefined} addLabel="Add certificate">
      {party.certifications.length === 0 ? (
        <Empty text="No certificates recorded." />
      ) : (
        <Table size="small" aria-label="Certificates">
          <TableHead>
            <TableRow>
              <TableCell>Certificate</TableCell>
              <TableCell>Number</TableCell>
              <TableCell>Valid</TableCell>
              {editable && <TableCell />}
            </TableRow>
          </TableHead>
          <TableBody>
            {party.certifications.map((c) => {
              const expired = c.valid_until !== null && c.valid_until < today;
              return (
                <TableRow key={c.id}>
                  <TableCell>
                    {humanize(c.cert_type)}
                    {c.issued_by && (
                      <Typography variant="body2" color="text.secondary">
                        {c.issued_by}
                      </Typography>
                    )}
                  </TableCell>
                  <TableCell>{c.certificate_no || "—"}</TableCell>
                  <TableCell>
                    {formatDate(c.valid_from)} – {formatDate(c.valid_until)}
                    {expired && <Chip size="small" color="error" variant="outlined" label="Expired" sx={{ ml: 1 }} />}
                  </TableCell>
                  {editable && (
                    <RowActions
                      label={`certificate ${humanize(c.cert_type)}`}
                      onEdit={() => setEditing(c)}
                      onDelete={() => mutation.mutate({ id: c.id, remove: true })}
                    />
                  )}
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      )}
      {editing && (
        <ItemDialog
          title={current ? "Change certificate" : "New certificate"}
          error={mutation.error}
          pending={mutation.isPending}
          onClose={close}
          initial={{
            cert_type: current?.cert_type ?? "AMFORI_BSCI",
            certificate_no: current?.certificate_no ?? "",
            issued_by: current?.issued_by ?? "",
            valid_from: current?.valid_from ?? "",
            valid_until: current?.valid_until ?? "",
          }}
          onSave={(values) =>
            mutation.mutate(
              {
                id: current?.id,
                body: {
                  ...values,
                  valid_from: text(values, "valid_from") || null,
                  valid_until: text(values, "valid_until") || null,
                  ...(current ? { row_version: current.row_version } : {}),
                },
              },
              { onSuccess: close },
            )
          }
          render={(v, set) => (
            <>
              <TextField select label="Certificate" value={text(v, "cert_type")} onChange={(e) => set("cert_type", e.target.value)}>
                {CERTIFICATIONS.map((c) => (
                  <MenuItem key={c} value={c}>
                    {humanize(c)}
                  </MenuItem>
                ))}
              </TextField>
              <TextField label="Number" value={text(v, "certificate_no")} onChange={(e) => set("certificate_no", e.target.value)} />
              <TextField label="Issued by" value={text(v, "issued_by")} onChange={(e) => set("issued_by", e.target.value)} />
              <Stack direction="row" spacing={2}>
                <TextField
                  label="Valid from"
                  type="date"
                  fullWidth
                  value={text(v, "valid_from")}
                  onChange={(e) => set("valid_from", e.target.value)}
                  slotProps={{ inputLabel: { shrink: true } }}
                />
                <TextField
                  label="Valid until"
                  type="date"
                  fullWidth
                  value={text(v, "valid_until")}
                  onChange={(e) => set("valid_until", e.target.value)}
                  slotProps={{ inputLabel: { shrink: true } }}
                  error={Boolean(fieldError(mutation.error, "valid_until"))}
                  helperText={fieldError(mutation.error, "valid_until")}
                />
              </Stack>
            </>
          )}
        />
      )}
    </Section>
  );
}

// --- supplier --------------------------------------------------------------------------------------
export function SupplierProfileSection({ party, editable }: { party: PartyDetail; editable: boolean }) {
  const profile: SupplierProfile = party.supplier_profile ?? {
    material_categories: [],
    lead_time_days: null,
    minimum_order: "",
    notes: "",
    row_version: 1,
  };
  const save = useSaveProfile(party.id, "supplier-profile");
  const [editing, setEditing] = useState(false);
  const [categories, setCategories] = useState<string[]>(profile.material_categories);
  const [leadTime, setLeadTime] = useState(String(profile.lead_time_days ?? ""));
  const [minimum, setMinimum] = useState(profile.minimum_order);
  const [notes, setNotes] = useState(profile.notes);

  if (!editing) {
    return (
      <Section title="Supplier profile" onAdd={editable ? () => setEditing(true) : undefined} addLabel="Change">
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, md: 6 }}>
            <Typography variant="body2" color="text.secondary">
              Supplies
            </Typography>
            <Stack direction="row" flexWrap="wrap" gap={0.5} sx={{ mt: 0.5 }}>
              {profile.material_categories.length === 0
                ? "—"
                : profile.material_categories.map((c) => <Chip key={c} size="small" label={humanize(c)} />)}
            </Stack>
          </Grid>
          <Fact label="Lead time (days)" value={formatNumber(profile.lead_time_days)} />
          <Fact label="Minimum order" value={profile.minimum_order || "—"} />
          {profile.notes && <Fact label="Notes" value={profile.notes} wide />}
        </Grid>
      </Section>
    );
  }
  return (
    <Section title="Supplier profile">
      <Stack spacing={2}>
        <Autocomplete
          multiple
          options={[...MATERIAL_CATEGORIES]}
          value={categories}
          getOptionLabel={humanize}
          onChange={(_, value) => setCategories(value)}
          renderInput={(params) => <TextField {...params} label="Supplies" />}
        />
        <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
          <TextField
            label="Lead time (days)"
            value={leadTime}
            onChange={(e) => setLeadTime(e.target.value)}
            error={Boolean(fieldError(save.error, "lead_time_days"))}
            helperText={fieldError(save.error, "lead_time_days")}
          />
          <TextField label="Minimum order" fullWidth value={minimum} onChange={(e) => setMinimum(e.target.value)} />
        </Stack>
        <TextField label="Notes" multiline minRows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        <FormProblem error={save.error} />
        <Stack direction="row" spacing={1} justifyContent="flex-end">
          <Button onClick={() => setEditing(false)}>Cancel</Button>
          <Button
            variant="contained"
            disabled={save.isPending}
            onClick={() =>
              save.mutate(
                { material_categories: categories, lead_time_days: numberOrNull(leadTime), minimum_order: minimum, notes },
                { onSuccess: () => setEditing(false) },
              )
            }
          >
            Save profile
          </Button>
        </Stack>
      </Stack>
    </Section>
  );
}
