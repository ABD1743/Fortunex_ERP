import {
  Alert,
  Autocomplete,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Grid,
  MenuItem,
  TextField,
  useMediaQuery,
} from "@mui/material";
import { useState } from "react";

import { fieldError } from "@/modules/masters/components/fieldError";
import { FormProblem } from "@/modules/masters/components/FormProblem";

import { type PersonRef, useCreateStandIn, useStandInOptions } from "../standIn";

const LABELS: Record<string, string> = {
  delegator_id: "Approver",
  delegate_id: "Stand-in",
  role: "Approvals",
  company_id: "Company",
  starts_on: "First day",
  ends_on: "Last day",
  reason: "Reason",
};
const MIN_REASON = 5;

function isoDay(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function daysLater(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00`);
  date.setDate(date.getDate() + days);
  return isoDay(date);
}

const personLabel = (p: PersonRef) => (p.job_title ? `${p.display_name}, ${p.job_title}` : p.display_name);

interface Props {
  /** Arrange it for somebody else (HR, administrators). */
  forOthers: boolean;
  onClose: () => void;
}

/** Hand approvals to a colleague for some days. Only people the rules allow are offered. */
export function StandInDialog({ forOthers, onClose }: Props) {
  const phone = useMediaQuery("(max-width:599.95px)");
  const today = isoDay(new Date());
  const [approver, setApprover] = useState<PersonRef | null>(null);
  const [delegate, setDelegate] = useState<PersonRef | null>(null);
  const [role, setRole] = useState("");
  const [company, setCompany] = useState("");
  const [startsOn, setStartsOn] = useState(today);
  const [endsOn, setEndsOn] = useState("");
  const [reason, setReason] = useState("");
  const options = useStandInOptions(approver?.id ?? "", role, company);
  const create = useCreateStandIn();
  const data = options.data;
  const ready = !forOthers || approver !== null;
  const maxDays = data?.max_days ?? 60;
  const people = ready ? (data?.people ?? []) : [];
  const complete = ready && delegate !== null && startsOn !== "" && endsOn !== "" && reason.trim().length >= MIN_REASON;

  const save = () => {
    if (!delegate) return;
    create.mutate(
      {
        delegator_id: approver?.id ?? null,
        delegate_id: delegate.id,
        role: role || null,
        company_id: company || null,
        starts_on: startsOn,
        ends_on: endsOn,
        reason: reason.trim(),
      },
      { onSuccess: onClose },
    );
  };

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" fullScreen={phone}>
      <DialogTitle>{forOthers ? "Stand-in for an approver" : "Stand-in for me"}</DialogTitle>
      <DialogContent>
        <Grid container spacing={2} sx={{ pt: 1 }}>
          {forOthers && (
            <Grid size={12}>
              <Autocomplete
                options={data?.approvers ?? []}
                getOptionLabel={personLabel}
                isOptionEqualToValue={(a, b) => a.id === b.id}
                value={approver}
                onChange={(_, value) => {
                  setApprover(value);
                  setDelegate(null);
                  setRole("");
                  setCompany("");
                }}
                renderInput={(params) => <TextField {...params} label="Approver who is away" required />}
              />
            </Grid>
          )}
          <Grid size={12}>
            <Autocomplete
              options={people}
              getOptionLabel={personLabel}
              isOptionEqualToValue={(a, b) => a.id === b.id}
              value={delegate}
              disabled={!ready}
              noOptionsText="Nobody can stand in for these approvals"
              onChange={(_, value) => setDelegate(value)}
              renderInput={(params) => (
                <TextField
                  {...params}
                  label="Stand-in"
                  required
                  error={Boolean(fieldError(create.error, "delegate_id"))}
                  helperText={
                    fieldError(create.error, "delegate_id") ?? "People whose own role forbids these approvals are not listed."
                  }
                />
              )}
            />
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField
              type="date"
              label="First day"
              fullWidth
              required
              value={startsOn}
              onChange={(e) => setStartsOn(e.target.value)}
              slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: today } }}
              error={Boolean(fieldError(create.error, "starts_on"))}
              helperText={fieldError(create.error, "starts_on")}
            />
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField
              type="date"
              label="Last day"
              fullWidth
              required
              value={endsOn}
              onChange={(e) => setEndsOn(e.target.value)}
              slotProps={{
                inputLabel: { shrink: true },
                htmlInput: startsOn ? { min: startsOn, max: daysLater(startsOn, maxDays) } : {},
              }}
              error={Boolean(fieldError(create.error, "ends_on"))}
              helperText={fieldError(create.error, "ends_on") ?? `At most ${maxDays} days`}
            />
          </Grid>
          {ready && (data?.roles.length ?? 0) > 1 && (
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField
                select
                label="Approvals"
                fullWidth
                value={role}
                onChange={(e) => {
                  setRole(e.target.value);
                  setDelegate(null);
                }}
              >
                <MenuItem value="">All approvals</MenuItem>
                {data?.roles.map((r) => (
                  <MenuItem key={r.code} value={r.code}>
                    As {r.name}
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
          )}
          {ready && (data?.companies.length ?? 0) > 1 && (
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField
                select
                label="Company"
                fullWidth
                value={company}
                onChange={(e) => {
                  setCompany(e.target.value);
                  setDelegate(null);
                }}
              >
                <MenuItem value="">All companies</MenuItem>
                {data?.companies.map((c) => (
                  <MenuItem key={c.id} value={c.id}>
                    {c.code}, {c.name}
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
          )}
          <Grid size={12}>
            <TextField
              label="Reason"
              placeholder="Annual leave"
              fullWidth
              required
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              slotProps={{ htmlInput: { maxLength: 300 } }}
            />
          </Grid>
          <Grid size={12}>
            <Alert severity="info">
              The stand-in can open and decide the documents that wait for {forOthers ? "the approver" : "you"}, and nothing else.{" "}
              {forOthers ? "The approver" : "You"} can still decide too; the first decision counts.
            </Alert>
          </Grid>
          {Boolean(create.error ?? options.error) && (
            <Grid size={12}>
              <FormProblem error={create.error ?? options.error} labels={LABELS} />
            </Grid>
          )}
        </Grid>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!complete || create.isPending} onClick={save}>
          Hand over approvals
        </Button>
      </DialogActions>
    </Dialog>
  );
}
