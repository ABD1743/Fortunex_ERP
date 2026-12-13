import { Box, ButtonBase, Paper, Skeleton, Stack, Typography } from "@mui/material";
import { Link } from "react-router";

import { tokens } from "@/design-system/theme";
import { navItems } from "@/modules/registry";
import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useCompany } from "@/shared/hooks/companyContext";

export function HomePage() {
  const { me, isLoading, error, activeCompany, companies } = useCompany();
  const items = navItems.filter((i) => i.path !== "/");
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
      {me && companies.length === 0 && (
        <ProblemAlert error={new Error("Your account has no company access yet. Ask the ERP administrator.")} />
      )}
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
