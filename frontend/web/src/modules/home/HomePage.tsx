import { Box, Card, CardContent, Skeleton, Stack, Typography } from "@mui/material";

import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useCompany } from "@/shared/hooks/companyContext";

export function HomePage() {
  const { me, isLoading, error, activeCompany, companies } = useCompany();

  return (
    <Stack spacing={2}>
      <Typography variant="h1">{me ? `Welcome, ${me.display_name.split(" ")[0]}` : "Welcome"}</Typography>
      <ProblemAlert error={error} />
      {isLoading && <Skeleton variant="rounded" height={96} />}
      {me && (
        <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { xs: "1fr", md: "repeat(3, 1fr)" } }}>
          <Card>
            <CardContent>
              <Typography variant="overline" color="text.secondary">
                Active company
              </Typography>
              <Typography variant="h3">{activeCompany?.legal_name ?? "None assigned"}</Typography>
              {activeCompany && (
                <Typography color="text.secondary">
                  {activeCompany.code} · {activeCompany.country_code} · {activeCompany.functional_currency}
                </Typography>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardContent>
              <Typography variant="overline" color="text.secondary">
                Companies you can work in
              </Typography>
              <Typography variant="h3">{companies.length}</Typography>
              <Typography color="text.secondary">{companies.map((c) => c.code).join(", ") || "—"}</Typography>
            </CardContent>
          </Card>
        </Box>
      )}
      {me && companies.length === 0 && (
        <ProblemAlert error={new Error("Your account has no company access yet. Ask the ERP administrator.")} />
      )}
    </Stack>
  );
}
