import { useMsal } from "@azure/msal-react";
import AppsIcon from "@mui/icons-material/Apps";
import { AppBar, Avatar, Box, IconButton, ListItemText, Menu, MenuItem, Toolbar, Tooltip, Typography } from "@mui/material";
import { useState } from "react";
import { Link as RouterLink } from "react-router";

import { tokens } from "@/design-system/theme";
import { NotificationBell } from "@/modules/notifications/NotificationBell";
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
  const { instance } = useMsal();
  const { me } = useCompany();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);

  return (
    <AppBar position="fixed" sx={{ bgcolor: tokens.appBar, zIndex: (t) => t.zIndex.drawer + 1 }}>
      <Toolbar variant="dense" sx={{ minHeight: tokens.appBarHeight, gap: 1 }}>
        <Tooltip title="Show or hide navigation">
          <IconButton color="inherit" edge="start" onClick={onToggleNav} aria-label="Toggle navigation">
            <AppsIcon />
          </IconButton>
        </Tooltip>
        <Typography component="span" sx={{ fontWeight: 600, fontSize: 15 }}>
          Fortunex ERP
        </Typography>
        <Box sx={{ flexGrow: 1 }} />
        <CompanySwitcher />
        <NotificationBell />
        <Tooltip title={me ? `${me.display_name} (${me.email})` : "Account"}>
          <IconButton color="inherit" onClick={(e) => setAnchor(e.currentTarget)} aria-label="Account menu">
            <Avatar sx={{ width: 28, height: 28, fontSize: 12, bgcolor: tokens.brand }}>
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
          <MenuItem component={RouterLink} to="/settings/notifications" onClick={() => setAnchor(null)}>
            Notification settings
          </MenuItem>
          <MenuItem onClick={() => void instance.logoutRedirect()}>Sign out</MenuItem>
        </Menu>
      </Toolbar>
    </AppBar>
  );
}
