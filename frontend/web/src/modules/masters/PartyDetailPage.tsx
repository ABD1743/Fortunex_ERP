import AutoAwesomeOutlined from "@mui/icons-material/AutoAwesomeOutlined";
import {
  Alert,
  Autocomplete,
  Box,
  Breadcrumbs,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  Grid,
  Link,
  Paper,
  Skeleton,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { type ReactNode, useState } from "react";
import { Link as RouterLink, useParams } from "react-router";

import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useAccess } from "@/shared/hooks/access";

import { useParties, useParty, usePartyAction } from "./api";
import { FormProblem } from "./components/FormProblem";
import { PartyStatusChip } from "./components/PartyStatusChip";
import { PARTY_KINDS, ROLE_LABELS, formatDate, humanize } from "./format";
import { PartyFormDialog } from "./PartyFormDialog";
import {
  AddressSection,
  CertificationSection,
  ContactSection,
  FactoryProfileSection,
  Section,
  SupplierProfileSection,
} from "./PartySections";
import type { PartyDetail, PartyStatus, PartySummary } from "./types";

const EDITABLE: PartyStatus[] = ["DRAFT", "ACTIVE", "ON_HOLD", "BLOCKED"];
const MERGEABLE: PartyStatus[] = ["ACTIVE", "ON_HOLD", "BLOCKED"];

type StatusTarget = "ACTIVE" | "ON_HOLD" | "BLOCKED";

/** The record of one party (buyer, brand, supplier, factory …): data, address book, profiles. */
export function PartyDetailPage() {
  const { partyId = "" } = useParams();
  const query = useParty(partyId);
  const [editing, setEditing] = useState(false);
  const [statusTarget, setStatusTarget] = useState<StatusTarget | null>(null);
  const [merging, setMerging] = useState(false);
  const submit = usePartyAction(partyId, "submit");
  const { can } = useAccess();
  const mayEdit = can("masters.edit_parties");

  if (query.isLoading) return <Skeleton variant="rounded" height={320} />;
  if (!query.data) return <ProblemAlert error={query.error} />;
  const party = query.data;
  const editable = mayEdit && EDITABLE.includes(party.status);
  const primaryKind = PARTY_KINDS.find((k) => party.roles.includes(k.role)) ?? PARTY_KINDS[0]!;

  return (
    <Stack spacing={2}>
      <Breadcrumbs>
        <Link component={RouterLink} to={primaryKind.path} underline="hover">
          {primaryKind.title}
        </Link>
        <Typography color="text.primary">{party.code}</Typography>
      </Breadcrumbs>

      <Paper sx={{ p: 2 }}>
        <Stack direction={{ xs: "column", md: "row" }} spacing={2} justifyContent="space-between">
          <Box>
            <Stack direction="row" spacing={1} alignItems="center">
              <Typography variant="h1">
                {party.code} · {party.name}
              </Typography>
              <PartyStatusChip status={party.status} />
            </Stack>
            <Stack direction="row" spacing={0.5} sx={{ mt: 1 }} flexWrap="wrap">
              {party.roles.map((r) => (
                <Chip key={r} size="small" label={ROLE_LABELS[r]} />
              ))}
              {party.is_related_party && <Chip size="small" color="secondary" variant="outlined" label="Related party" />}
              {party.ai_generated && (
                <Chip
                  size="small"
                  color="secondary"
                  variant="outlined"
                  icon={<AutoAwesomeOutlined />}
                  label={party.ai_reviewed_at ? "AI draft, reviewed" : "AI draft"}
                />
              )}
            </Stack>
          </Box>
          <Stack direction="row" spacing={1} alignItems="flex-start" flexWrap="wrap">
            {editable && <Button onClick={() => setEditing(true)}>Change</Button>}
            {mayEdit && party.status === "DRAFT" && (
              <Button
                variant="contained"
                disabled={submit.isPending}
                onClick={() => submit.mutate({ row_version: party.row_version })}
              >
                Submit for approval
              </Button>
            )}
            {mayEdit && party.status === "ACTIVE" && <Button onClick={() => setStatusTarget("ON_HOLD")}>Put on hold</Button>}
            {mayEdit && (party.status === "ACTIVE" || party.status === "ON_HOLD") && (
              <Button color="error" onClick={() => setStatusTarget("BLOCKED")}>
                Block
              </Button>
            )}
            {mayEdit && (party.status === "ON_HOLD" || party.status === "BLOCKED") && (
              <Button variant="contained" onClick={() => setStatusTarget("ACTIVE")}>
                Reactivate
              </Button>
            )}
            {can("masters.merge_parties") && MERGEABLE.includes(party.status) && <Button onClick={() => setMerging(true)}>Merge into…</Button>}
          </Stack>
        </Stack>
        <Box sx={{ mt: 2 }}>
          <StatusNote party={party} />
          <ProblemAlert error={submit.error} />
        </Box>
      </Paper>

      <Section title="General">
        <Grid container spacing={2}>
          <Fact label="Short name">{party.short_name || "—"}</Fact>
          <Fact label="Country">{party.country_name}</Fact>
          <Fact label="Scope">{humanize(party.business_scope)}</Fact>
          <Fact label="Currency">{party.default_currency ?? "—"}</Fact>
          <Fact label="Tax ids">
            {Object.keys(party.tax_ids).length === 0
              ? "—"
              : Object.entries(party.tax_ids)
                  .map(([k, v]) => `${k} ${v}`)
                  .join(" · ")}
          </Fact>
          <Fact label={party.roles.includes("BRAND") ? "Brand owner" : "Parent company"}>
            {party.parent_party ? (
              <Link component={RouterLink} to={`/masters/parties/${party.parent_party.id}`}>
                {party.parent_party.code} — {party.parent_party.name}
              </Link>
            ) : (
              "—"
            )}
          </Fact>
          <Fact label="Companies">{party.companies.map((c) => c.code).join(", ") || "All"}</Fact>
          <Fact label="Website">{party.website || "—"}</Fact>
          <Fact label="Approved">
            {party.approved_at ? `${formatDate(party.approved_at)} by ${party.approved_by_name ?? "—"}` : "—"}
          </Fact>
          {party.notes && (
            <Grid size={12}>
              <Typography variant="body2" color="text.secondary">
                Notes
              </Typography>
              <Typography sx={{ whiteSpace: "pre-wrap" }}>{party.notes}</Typography>
            </Grid>
          )}
        </Grid>
      </Section>

      {party.brands.length > 0 && (
        <Section title="Brands">
          <Stack direction="row" spacing={1} flexWrap="wrap">
            {party.brands.map((b) => (
              <Chip
                key={b.id}
                component={RouterLink}
                to={`/masters/parties/${b.id}`}
                clickable
                label={`${b.code} — ${b.name}`}
              />
            ))}
          </Stack>
        </Section>
      )}

      {party.roles.includes("FACTORY") && (
        <>
          <FactoryProfileSection party={party} editable={editable} />
          <CertificationSection party={party} editable={editable} />
        </>
      )}
      {party.roles.includes("MATERIAL_SUPPLIER") && <SupplierProfileSection party={party} editable={editable} />}
      <AddressSection party={party} editable={editable} />
      <ContactSection party={party} editable={editable} />

      {editing && (
        <PartyFormDialog
          open
          role={primaryKind.role}
          party={party}
          onClose={() => setEditing(false)}
          onSaved={() => undefined}
        />
      )}
      {statusTarget && <StatusDialog party={party} target={statusTarget} onClose={() => setStatusTarget(null)} />}
      {merging && <MergeDialog party={party} onClose={() => setMerging(false)} />}
    </Stack>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Grid size={{ xs: 12, sm: 6, md: 4 }}>
      <Typography variant="body2" color="text.secondary">
        {label}
      </Typography>
      <Typography component="div">{children}</Typography>
    </Grid>
  );
}

function StatusNote({ party }: { party: PartyDetail }) {
  switch (party.status) {
    case "DRAFT":
      return (
        <Alert severity="info">
          {party.status_reason ? `${party.status_reason}. ` : ""}A draft cannot be used on orders or contracts. Submit it
          for approval when the data is complete.
        </Alert>
      );
    case "PENDING_APPROVAL":
      return <Alert severity="info">Waiting for approval by the Commercial Head. It cannot be changed meanwhile.</Alert>;
    case "ON_HOLD":
      return <Alert severity="warning">On hold: {party.status_reason}. No new documents can use it.</Alert>;
    case "BLOCKED":
      return <Alert severity="error">Blocked: {party.status_reason}. Stop work with this party.</Alert>;
    case "REJECTED":
      return <Alert severity="error">Rejected in approval. Its code stays reserved.</Alert>;
    case "MERGED":
      return (
        <Alert severity="warning">
          Merged into{" "}
          {party.merged_into && (
            <Link component={RouterLink} to={`/masters/parties/${party.merged_into.id}`}>
              {party.merged_into.code} — {party.merged_into.name}
            </Link>
          )}
          : {party.status_reason}
        </Alert>
      );
    default:
      return null;
  }
}

const STATUS_TITLES: Record<StatusTarget, string> = {
  ACTIVE: "Reactivate",
  ON_HOLD: "Put on hold",
  BLOCKED: "Block",
};

function StatusDialog({ party, target, onClose }: { party: PartyDetail; target: StatusTarget; onClose: () => void }) {
  const action = usePartyAction(party.id, "status");
  const [reason, setReason] = useState("");
  const needsReason = target !== "ACTIVE";
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>
        {STATUS_TITLES[target]} {party.code}
      </DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <TextField
            label="Reason"
            required={needsReason}
            multiline
            minRows={2}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            slotProps={{ htmlInput: { maxLength: 300 } }}
          />
          <FormProblem error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          color={target === "BLOCKED" ? "error" : "primary"}
          disabled={action.isPending || (needsReason && !reason.trim())}
          onClick={() =>
            action.mutate({ row_version: party.row_version, status: target, reason }, { onSuccess: onClose })
          }
        >
          {STATUS_TITLES[target]}
        </Button>
      </DialogActions>
    </Dialog>
  );
}

function MergeDialog({ party, onClose }: { party: PartyDetail; onClose: () => void }) {
  const action = usePartyAction(party.id, "merge");
  const [search, setSearch] = useState("");
  const [target, setTarget] = useState<PartySummary | null>(null);
  const [reason, setReason] = useState("");
  const candidates = useParties({ role: "", status: "ACTIVE", search }, 1);
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>Merge {party.code} into another party</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <DialogContentText>
            Use this for duplicates. {party.code} keeps its history and code, and can no longer be used on new documents.
          </DialogContentText>
          <Autocomplete
            options={(candidates.data?.results ?? []).filter((p) => p.id !== party.id)}
            value={target}
            onChange={(_, value) => setTarget(value)}
            onInputChange={(_, value) => setSearch(value)}
            filterOptions={(options) => options}
            getOptionLabel={(p) => `${p.code} — ${p.name}`}
            isOptionEqualToValue={(a, b) => a.id === b.id}
            renderInput={(params) => <TextField {...params} label="Keep this party" required />}
          />
          <TextField
            label="Reason"
            required
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            slotProps={{ htmlInput: { maxLength: 300 } }}
          />
          <FormProblem error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          color="warning"
          disabled={action.isPending || !target || !reason.trim()}
          onClick={() =>
            action.mutate(
              { row_version: party.row_version, into_party_id: target!.id, reason },
              { onSuccess: onClose },
            )
          }
        >
          Merge
        </Button>
      </DialogActions>
    </Dialog>
  );
}
