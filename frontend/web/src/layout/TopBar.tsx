import MenuIcon from "@mui/icons-material/Menu";
import { AppBar, Avatar, Box, IconButton, ListItemText, Menu, MenuItem, Toolbar, Tooltip, Typography } from "@mui/material";
import { useState } from "react";
import { Link as RouterLink } from "react-router";

import { Logo } from "@/design-system/Logo";
import { tokens } from "@/design-system/theme";
import { NotificationBell } from "@/modules/notifications/NotificationBell";
import { useAuth } from "@/shared/auth/authContext";
import { useCompany } from "@/shared/hooks/companyContext";

import { CompanySwitcher } from "./CompanySwitcher";

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

export function TopBar({ onToggleNav }: { onToggleNav: () => void }) {
  const { signOut, passwordLogin } = useAuth();
  const { me } = useCompany();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);

  return (
    <AppBar position="fixed" sx={{ bgcolor: tokens.appBar, borderBottom: `2px solid ${tokens.yellow}`, zIndex: (t) => t.zIndex.drawer + 1 }}>
      <Toolbar variant="dense" sx={{ minHeight: tokens.appBarHeight, gap: 1 }}>
        <Tooltip title="Show or hide navigation">
          <IconButton color="inherit" edge="start" onClick={onToggleNav} aria-label="Toggle navigation">
            <MenuIcon />
          </IconButton>
        </Tooltip>
        <Box
          component={RouterLink}
          to="/"
          aria-label="Fortunex ERP, home"
          sx={{ display: "flex", alignItems: "center", gap: 1, color: "inherit", textDecoration: "none", minWidth: 0 }}
        >
          <Logo height={32} variant="mark" sx={{ display: { xs: "block", sm: "none" } }} />
          <Logo height={32} variant="row" ink={tokens.appBarText} sx={{ display: { xs: "none", sm: "block" } }} />
          <Typography component="span" sx={{ fontWeight: 600, fontSize: 15, letterSpacing: 1, color: tokens.yellow }}>
            ERP
          </Typography>
        </Box>
        <Box sx={{ flexGrow: 1 }} />
        <CompanySwitcher />
        <NotificationBell />
        <Tooltip title={me ? [me.display_name, me.email && `(${me.email})`].filter(Boolean).join(" ") : "Account"}>
          <IconButton color="inherit" onClick={(e) => setAnchor(e.currentTarget)} aria-label="Account menu">
            <Avatar sx={{ width: 28, height: 28, fontSize: 12, fontWeight: 600, bgcolor: tokens.yellow, color: tokens.charcoal }}>
              {me ? initials(me.display_name) : ""}
            </Avatar>
          </IconButton>
        </Tooltip>
        <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
          {me && (
            <MenuItem disabled>
              <ListItemText primary={me.display_name} secondary={me.email} />
            </MenuItem>
          )}
          <MenuItem component={RouterLink} to="/approvals/stand-in" onClick={() => setAnchor(null)}>
            Stand-ins for approvals
          </MenuItem>
          <MenuItem component={RouterLink} to="/settings/notifications" onClick={() => setAnchor(null)}>
            Notification settings
          </MenuItem>
          {passwordLogin && (
            <MenuItem component={RouterLink} to="/settings/password" onClick={() => setAnchor(null)}>
              Change password
            </MenuItem>
          )}
          <MenuItem onClick={signOut}>Sign out</MenuItem>
        </Menu>
      </Toolbar>
    </AppBar>
  );
}
