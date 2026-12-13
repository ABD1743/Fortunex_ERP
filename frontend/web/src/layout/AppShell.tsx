import { Box, useMediaQuery } from "@mui/material";
import { useState } from "react";
import { Outlet } from "react-router";

import { tokens } from "@/design-system/theme";

import { NavRail } from "./NavRail";
import { TopBar } from "./TopBar";

export function AppShell() {
  const wide = useMediaQuery("(min-width:1024px)");
  const phone = useMediaQuery("(max-width:599.95px)");
  const [expanded, setExpanded] = useState<boolean | null>(null);
  const isExpanded = expanded ?? wide;

  return (
    <Box sx={{ display: "flex", minHeight: "100vh", bgcolor: "background.default" }}>
      <TopBar onToggleNav={() => setExpanded(!isExpanded)} />
      <NavRail expanded={isExpanded} overlay={phone} onClose={() => setExpanded(false)} />
      <Box component="main" sx={{ flexGrow: 1, mt: `${tokens.appBarHeight + 2}px`, p: { xs: 1.5, md: 3 }, minWidth: 0 }}>
        <Outlet />
      </Box>
    </Box>
  );
}
