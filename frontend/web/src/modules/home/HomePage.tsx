import { Alert, Box, ButtonBase, Paper, Skeleton, Stack, Typography } from "@mui/material";
import { Link } from "react-router";

import { tokens } from "@/design-system/theme";
import { visibleNavItems } from "@/modules/registry";
import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useAccess } from "@/shared/hooks/access";
import { useCompany } from "@/shared/hooks/companyContext";

const ATTENTION = {
  no_company: "Your account has no company access yet. Ask the ERP administrator.",
  no_role: "You have no role yet, so most of the ERP is closed to you. Ask the ERP administrator.",
  no_team: "You are not in a business team yet, so you see no team documents or orders. Ask the ERP administrator.",
};

export function HomePage() {
  const { me, isLoading, error, activeCompany, companies } = useCompany();
  const { can } = useAccess();
  const items = visibleNavItems(can).filter((i) => i.path !== "/");
  const groups = [...new Set(items.map((i) => i.group))];

  return (
    <Stack spacing={3}>
      <Paper sx={{ p: { xs: 2, md: 3 }, borderLeft: `5px solid ${tokens.yellow}` }}>
        <Typography variant="h1">{me ? `Welcome, ${me.display_name}` : "Welcome"}</Typography>
        {isLoading && <Skeleton width={280} />}
        {activeCompany && (
          <Typography color="text.secondary" sx={{ mt: 0.5 }}>
            You work in <strong>{activeCompany.legal_name}</strong> ({activeCompany.code} · {activeCompany.country_code} ·{" "}
            {activeCompany.functional_currency}).
            {companies.length > 1 && ` Switch between your ${companies.length} companies at the top.`}
          </Typography>
        )}
      </Paper>
      <ProblemAlert error={error} />
      {me?.needs_attention.map((reason) => (
        <Alert key={reason} severity="warning">
          {ATTENTION[reason]}
        </Alert>
      ))}
      {groups.map((group) => (
        <Box component="section" key={group} aria-label={group}>
          <Typography variant="h3" component="h2" sx={{ mb: 1 }}>
            {group}
          </Typography>
          <Box sx={{ display: "grid", gap: 1.5, gridTemplateColumns: "repeat(auto-fill, minmax(min(200px, 100%), 1fr))" }}>
            {items
              .filter((i) => i.group === group)
              .map((item) => (
                <ButtonBase
                  key={item.path}
                  component={Link}
                  to={item.path}
                  sx={{
                    justifyContent: "flex-start",
                    gap: 1.5,
                    p: 1.5,
                    bgcolor: "background.paper",
                    border: `1px solid ${tokens.border}`,
                    borderRadius: 1.5,
                    "&:hover, &.Mui-focusVisible": { borderColor: tokens.yellowEdge, bgcolor: tokens.yellowTint },
                  }}
                >
                  <Box sx={{ display: "flex", p: 1, borderRadius: 1, bgcolor: tokens.yellow, color: tokens.charcoal }}>
                    {item.icon}
                  </Box>
                  <Typography sx={{ fontWeight: 600 }}>{item.label}</Typography>
                </ButtonBase>
              ))}
          </Box>
        </Box>
      ))}
    </Stack>
  );
}
