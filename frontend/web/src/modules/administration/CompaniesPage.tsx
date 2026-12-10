import { Paper, Skeleton, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from "@mui/material";
import { useQuery } from "@tanstack/react-query";

import { useApi } from "@/shared/api/apiContext";
import type { Company, Page } from "@/shared/api/types";
import { ProblemAlert } from "@/shared/components/ProblemAlert";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function CompaniesPage() {
  const api = useApi();
  const query = useQuery({
    queryKey: ["tenancy", "companies"],
    queryFn: ({ signal }) => api.get<Page<Company>>("/api/v1/tenancy/companies", { signal }),
  });

  return (
    <Stack spacing={2}>
      <Typography variant="h1">Companies</Typography>
      <ProblemAlert error={query.error} />
      {query.isLoading && <Skeleton variant="rounded" height={160} />}
      {query.data && (
        <TableContainer component={Paper}>
          <Table size="small" aria-label="Companies">
            <TableHead>
              <TableRow>
                <TableCell>Code</TableCell>
                <TableCell>Legal name</TableCell>
                <TableCell>Doc prefix</TableCell>
                <TableCell>Country</TableCell>
                <TableCell>Currency</TableCell>
                <TableCell>Fiscal year starts</TableCell>
                <TableCell>Time zone</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {query.data.results.map((c) => (
                <TableRow key={c.id} hover>
                  <TableCell>{c.code}</TableCell>
                  <TableCell>{c.legal_name}</TableCell>
                  <TableCell>{c.doc_prefix}</TableCell>
                  <TableCell>{c.country_code}</TableCell>
                  <TableCell>{c.functional_currency}</TableCell>
                  <TableCell>{MONTHS[c.fiscal_year_start_month - 1]}</TableCell>
                  <TableCell>{c.timezone}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Stack>
  );
}
