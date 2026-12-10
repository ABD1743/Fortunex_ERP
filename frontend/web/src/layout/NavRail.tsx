import { Drawer, List, ListItemButton, ListItemIcon, ListItemText, ListSubheader, Tooltip } from "@mui/material";
import { NavLink } from "react-router";

import { tokens } from "@/design-system/theme";
import { navItems } from "@/modules/registry";

export function NavRail({ expanded }: { expanded: boolean }) {
  const width = expanded ? tokens.navWidth : tokens.navWidthCollapsed;
  const groups = [...new Set(navItems.map((i) => i.group))];

  return (
    <Drawer
      variant="permanent"
      sx={{
        width,
        flexShrink: 0,
        "& .MuiDrawer-paper": {
          width,
          boxSizing: "border-box",
          top: tokens.appBarHeight,
          height: `calc(100% - ${tokens.appBarHeight}px)`,
          bgcolor: "#F3F2F1",
          overflowX: "hidden",
          transition: "width 120ms ease",
        },
      }}
    >
      <nav aria-label="Main navigation">
        {groups.map((group) => (
          <List key={group} dense subheader={expanded ? <ListSubheader sx={{ bgcolor: "inherit", lineHeight: "32px" }}>{group}</ListSubheader> : undefined}>
            {navItems
              .filter((i) => i.group === group)
              .map((item) => (
                <Tooltip key={item.path} title={expanded ? "" : item.label} placement="right">
                  <ListItemButton
                    component={NavLink}
                    to={item.path}
                    end={item.path === "/"}
                    sx={{ "&.active": { bgcolor: "#E1DFDD", borderLeft: `3px solid ${tokens.brand}` } }}
                  >
                    <ListItemIcon sx={{ minWidth: 32 }}>{item.icon}</ListItemIcon>
                    {expanded && <ListItemText primary={item.label} />}
                  </ListItemButton>
                </Tooltip>
              ))}
          </List>
        ))}
      </nav>
    </Drawer>
  );
}
