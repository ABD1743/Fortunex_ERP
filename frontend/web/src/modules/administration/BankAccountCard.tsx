import EditOutlined from "@mui/icons-material/EditOutlined";
import { Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Paper, Stack, Typography } from "@mui/material";
import { type ReactNode, useState } from "react";

import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useAccess } from "@/shared/hooks/access";

import { type BankAccount, PURPOSES, useBankNumbers, useVerifyBankAccount } from "./bankAccounts";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Box sx={{ minWidth: 0 }}>
      <Typography component="dt" variant="caption" color="text.secondary">
        {label}
      </Typography>
      <Typography component="dd" variant="body2" sx={{ m: 0, overflowWrap: "anywhere", fontVariantNumeric: "tabular-nums" }}>
        {children}
      </Typography>
    </Box>
  );
}

function state(account: BankAccount): { label: string; color: "success" | "warning" | "default" } {
  if (!account.is_active) return { label: "Not in use", color: "default" };
  if (account.verified_by) return { label: "Verified", color: "success" };
  if (!account.account_no_masked && !account.iban_masked) return { label: "Number missing", color: "warning" };
  return { label: "Waiting for check", color: "warning" };
}

export function BankAccountCard({ account, onEdit }: { account: BankAccount; onEdit: () => void }) {
  const [checking, setChecking] = useState(false);
  const numbers = useBankNumbers();
  const { can } = useAccess();
  const hasNumber = Boolean(account.account_no_masked || account.iban_masked);
  const { label, color } = state(account);
  return (
    <Paper sx={{ p: 2, display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Stack direction="row" spacing={1} alignItems="flex-start" justifyContent="space-between">
        <Typography variant="h3" component="h3" sx={{ minWidth: 0 }}>
          {account.bank_name}
        </Typography>
        <Chip size="small" label={label} color={color} variant="outlined" />
      </Stack>
      <Box component="dl" sx={{ m: 0, display: "grid", gap: 1, gridTemplateColumns: "repeat(2, minmax(0, 1fr))" }}>
        <Field label="Account number">{numbers.data?.account_no || account.account_no_masked || "—"}</Field>
        <Field label="SWIFT code">{account.swift_code}</Field>
        {account.iban_masked && <Field label="IBAN">{numbers.data?.iban || account.iban_masked}</Field>}
        <Field label="Currency">{account.currency ?? "Not stated"}</Field>
        <Field label="Used to">
          {PURPOSES[account.purpose]}
          {account.is_default_collection && " (default)"}
        </Field>
        <Field label="Account holder">{account.beneficiary_name}</Field>
      </Box>
      <Typography variant="body2" color="text.secondary">
        {[account.branch_name, account.bank_address].filter(Boolean).join(", ") || "No bank address"}
      </Typography>
      {account.numbers_differ && (
        <Alert severity="warning">The IBAN does not contain this account number. Check both with the bank.</Alert>
      )}
      <ProblemAlert error={numbers.error} />
      <Stack direction="row" spacing={1} sx={{ mt: "auto", flexWrap: "wrap" }} useFlexGap>
        {can("masters.manage_company_banks") && (
          <Button startIcon={<EditOutlined />} onClick={onEdit} aria-label={`Change ${account.bank_name}`}>
            Change
          </Button>
        )}
        {hasNumber && can("masters.view_bank_numbers") && (
          <Button
            disabled={numbers.isPending}
            onClick={() => (numbers.data ? numbers.reset() : numbers.mutate(account))}
            aria-label={`${numbers.data ? "Hide" : "Show"} number of ${account.bank_name}`}
          >
            {numbers.data ? "Hide number" : "Show number"}
          </Button>
        )}
        {hasNumber && !account.verified_by && account.is_active && can("masters.verify_company_banks") && (
          <Button
            variant="contained"
            disabled={account.entered_by_me}
            onClick={() => setChecking(true)}
            aria-label={`Verify ${account.bank_name}`}
          >
            Verify
          </Button>
        )}
      </Stack>
      <Typography variant="caption" color="text.secondary">
        {account.verified_by
          ? `Entered by ${account.details_changed_by}, verified by ${account.verified_by}`
          : `Entered by ${account.entered_by_me ? "you; another person has to verify it" : account.details_changed_by}`}
      </Typography>
      {checking && <VerifyDialog account={account} onClose={() => setChecking(false)} />}
    </Paper>
  );
}

function VerifyDialog({ account, onClose }: { account: BankAccount; onClose: () => void }) {
  const verify = useVerifyBankAccount();
  return (
    <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>Verify this bank account?</DialogTitle>
      <DialogContent>
        <Stack spacing={2}>
          <Typography>
            Confirm that you compared the account number, SWIFT code and account holder of {account.bank_name} with a
            document from the bank.
          </Typography>
          <ProblemAlert error={verify.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          disabled={verify.isPending}
          onClick={() => verify.mutate(account, { onSuccess: onClose })}
        >
          I compared them
        </Button>
      </DialogActions>
    </Dialog>
  );
}
