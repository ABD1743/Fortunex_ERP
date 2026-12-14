import AddOutlined from "@mui/icons-material/AddOutlined";
import { Box, Button, Paper, Skeleton, Stack, Typography } from "@mui/material";
import { useState } from "react";

import { tokens } from "@/design-system/theme";
import type { Company } from "@/shared/api/types";
import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useAccess } from "@/shared/hooks/access";

import { BankAccountCard } from "./BankAccountCard";
import { BankAccountDialog } from "./BankAccountDialog";
import { type BankAccount, useBankAccounts, useCompanies } from "./bankAccounts";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export function CompaniesPage() {
  const companies = useCompanies();
  const banks = useBankAccounts();
  const [editing, setEditing] = useState<{ company: Company; account?: BankAccount } | null>(null);

  return (
    <Stack spacing={2}>
      <Box>
        <Typography variant="h1">Companies and banks</Typography>
        <Typography color="text.secondary">
          A bank account can be used on documents after a second person has verified it.
        </Typography>
      </Box>
      <ProblemAlert error={companies.error ?? banks.error} />
      {(companies.isLoading || banks.isLoading) && <Skeleton variant="rounded" height={240} />}
      {banks.data &&
        companies.data?.results.map((company) => (
          <CompanySection
            key={company.id}
            company={company}
            accounts={banks.data.filter((a) => a.company_id === company.id)}
            onEdit={(account) => setEditing({ company, account })}
          />
        ))}
      {editing && <BankAccountDialog {...editing} onClose={() => setEditing(null)} />}
    </Stack>
  );
}

function CompanySection({
  company,
  accounts,
  onEdit,
}: {
  company: Company;
  accounts: BankAccount[];
  onEdit: (account?: BankAccount) => void;
}) {
  const mayEdit = useAccess().can("masters.manage_company_banks");
  const facts = [
    `Documents start with ${company.doc_prefix}`,
    company.country_code,
    company.functional_currency,
    `Fiscal year from ${MONTHS[company.fiscal_year_start_month - 1]}`,
    company.timezone,
  ];
  return (
    <Paper component="section" aria-label={company.legal_name} sx={{ borderTop: `3px solid ${tokens.yellow}` }}>
      <Stack
        direction={{ xs: "column", sm: "row" }}
        spacing={1}
        justifyContent="space-between"
        alignItems={{ xs: "flex-start", sm: "center" }}
        sx={{ p: 2 }}
      >
        <Box>
          <Typography variant="h2">
            {company.code} · {company.legal_name}
          </Typography>
          <Typography variant="body2" color="text.secondary">
            {facts.join(" · ")}
          </Typography>
        </Box>
        {mayEdit && (
          <Button
            variant="outlined"
            startIcon={<AddOutlined />}
            onClick={() => onEdit()}
            aria-label={`Add bank account for ${company.code}`}
            sx={{ flexShrink: 0 }}
          >
            Bank account
          </Button>
        )}
      </Stack>
      <Box
        sx={{
          px: 2,
          pb: 2,
          display: "grid",
          gap: 2,
          gridTemplateColumns: { xs: "minmax(0, 1fr)", md: "repeat(2, minmax(0, 1fr))", xl: "repeat(3, minmax(0, 1fr))" },
        }}
      >
        {accounts.length === 0 && <Typography color="text.secondary">No bank account entered yet.</Typography>}
        {accounts.map((account) => (
          <BankAccountCard key={account.id} account={account} onEdit={() => onEdit(account)} />
        ))}
      </Box>
    </Paper>
  );
}
