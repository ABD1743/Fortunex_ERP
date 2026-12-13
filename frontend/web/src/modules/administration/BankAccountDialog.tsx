import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  Grid,
  MenuItem,
  Switch,
  TextField,
  useMediaQuery,
} from "@mui/material";
import { useState } from "react";

import { useCurrencies } from "@/modules/masters/api";
import { fieldError } from "@/modules/masters/components/fieldError";
import { FormProblem } from "@/modules/masters/components/FormProblem";
import type { Company } from "@/shared/api/types";

import { type BankAccount, type BankAccountInput, type BankPurpose, PURPOSES, useSaveBankAccount } from "./bankAccounts";

const LABELS: Record<string, string> = {
  bank_name: "Bank",
  swift_code: "SWIFT code",
  account_no: "Account number",
  iban: "IBAN",
  beneficiary_name: "Account holder",
  bank_address: "Bank address",
  currency: "Currency",
  is_default_collection: "Default",
};

interface Props {
  company: Company;
  account?: BankAccount;
  onClose: () => void;
}

/** Enter or change one bank account. A stored number is never sent here: an empty box keeps it. */
export function BankAccountDialog({ company, account, onClose }: Props) {
  const phone = useMediaQuery("(max-width:599.95px)");
  const save = useSaveBankAccount(company.id, account);
  const currencies = useCurrencies(true);
  const [input, setInput] = useState({
    bank_name: account?.bank_name ?? "",
    swift_code: account?.swift_code ?? "",
    beneficiary_name: account?.beneficiary_name ?? company.legal_name,
    branch_name: account?.branch_name ?? "",
    bank_address: account?.bank_address ?? "",
    account_no: "",
    iban: "",
    currency: account?.currency ?? "",
    purpose: account?.purpose ?? ("BOTH" as BankPurpose),
    is_default_collection: account?.is_default_collection ?? false,
    is_active: account?.is_active ?? true,
  });
  const set = (values: Partial<typeof input>) => setInput((cur) => ({ ...cur, ...values }));

  const submit = () => {
    const { account_no, iban, currency, ...rest } = input;
    const body: BankAccountInput = { ...rest, currency: currency || null };
    if (account_no.trim()) body.account_no = account_no;
    if (iban.trim()) body.iban = iban;
    save.mutate(body, { onSuccess: onClose });
  };

  const text = (key: "bank_name" | "swift_code" | "beneficiary_name" | "branch_name" | "bank_address" | "account_no" | "iban", label: string, help?: string, required = false) => (
    <TextField
      label={label}
      fullWidth
      required={required}
      autoComplete="off"
      value={input[key]}
      onChange={(e) => set({ [key]: e.target.value })}
      error={Boolean(fieldError(save.error, key))}
      helperText={fieldError(save.error, key) ?? help}
    />
  );
  const keep = (masked?: string) => (masked ? `Stored: ${masked}. Leave empty to keep it.` : undefined);

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" fullScreen={phone}>
      <DialogTitle>{account ? `${account.bank_name}, ${company.code}` : `New bank account, ${company.code}`}</DialogTitle>
      <DialogContent>
        <Grid container spacing={2} sx={{ pt: 1 }}>
          {account?.verified_by && (
            <Grid size={12}>
              <Alert severity="info">A change of the bank, numbers, holder or currency has to be verified again.</Alert>
            </Grid>
          )}
          <Grid size={{ xs: 12, sm: 8 }}>{text("bank_name", "Bank", undefined, true)}</Grid>
          <Grid size={{ xs: 12, sm: 4 }}>{text("swift_code", "SWIFT code", undefined, true)}</Grid>
          <Grid size={12}>{text("beneficiary_name", "Account holder", "As written in the bank's letter", true)}</Grid>
          <Grid size={{ xs: 12, sm: 6 }}>{text("account_no", "Account number", keep(account?.account_no_masked))}</Grid>
          <Grid size={{ xs: 12, sm: 6 }}>{text("iban", "IBAN", keep(account?.iban_masked))}</Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField
              select
              label="Currency"
              fullWidth
              value={input.currency}
              onChange={(e) => set({ currency: e.target.value })}
              error={Boolean(fieldError(save.error, "currency"))}
              helperText={fieldError(save.error, "currency")}
            >
              <MenuItem value="">Not stated</MenuItem>
              {(currencies.data ?? []).map((c) => (
                <MenuItem key={c.code} value={c.code}>
                  {c.code}
                </MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField
              select
              label="Used to"
              fullWidth
              value={input.purpose}
              onChange={(e) => set({ purpose: e.target.value as BankPurpose })}
            >
              {Object.entries(PURPOSES).map(([value, label]) => (
                <MenuItem key={value} value={value}>
                  {label}
                </MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid size={12}>{text("branch_name", "Branch")}</Grid>
          <Grid size={12}>{text("bank_address", "Bank address")}</Grid>
          <Grid size={12}>
            <FormControlLabel
              control={
                <Switch
                  checked={input.is_default_collection}
                  onChange={(_, checked) => set({ is_default_collection: checked })}
                />
              }
              label="Default account for buyers' payments in this currency"
            />
            <FormControlLabel
              control={<Switch checked={input.is_active} onChange={(_, checked) => set({ is_active: checked })} />}
              label="In use"
            />
          </Grid>
          <Grid size={12}>
            <FormProblem error={save.error} labels={LABELS} />
          </Grid>
        </Grid>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          disabled={save.isPending || !input.bank_name.trim() || !input.swift_code.trim() || !input.beneficiary_name.trim()}
          onClick={submit}
        >
          Save
        </Button>
      </DialogActions>
    </Dialog>
  );
}
