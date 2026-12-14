import { Drawer, List, ListItemButton, ListItemIcon, ListItemText, ListSubheader, Tooltip } from "@mui/material";
import { NavLink } from "react-router";

import { tokens } from "@/design-system/theme";
import { visibleNavItems } from "@/modules/registry";
import { useAccess } from "@/shared/hooks/access";

const TOP = tokens.appBarHeight + 2; // the app bar and its yellow line

interface Props {
  expanded: boolean;
  /** On a phone the menu lies over the page and closes after a choice, instead of taking its width. */
  overlay: boolean;
  onClose: () => void;
}

export function NavRail({ expanded, overlay, onClose }: Props) {
  const width = expanded ? tokens.navWidth : tokens.navWidthCollapsed;
  const { can } = useAccess();
  const navItems = visibleNavItems(can);
  const groups = [...new Set(navItems.map((i) => i.group))];

  return (
    <Drawer
      variant={overlay ? "temporary" : "permanent"}
      open={overlay ? expanded : true}
      onClose={onClose}
      sx={{
        width: overlay ? undefined : width,
        flexShrink: 0,
        "& .MuiDrawer-paper": {
          width,
          boxSizing: "border-box",
          top: TOP,
          height: `calc(100% - ${TOP}px)`,
          bgcolor: tokens.navSurface,
          border: "none",
          borderRight: `1px solid ${tokens.border}`,
          overflowX: "hidden",
          transition: overlay ? undefined : "width 120ms ease",
        },
      }}
    >
      <nav aria-label="Main navigation">
        {groups.map((group) => (
          <List
            key={group}
            dense
            subheader={
              expanded ? (
                <ListSubheader disableSticky sx={{ bgcolor: "inherit", lineHeight: "32px", fontWeight: 600 }}>
                  {group}
                </ListSubheader>
              ) : undefined
            }
          >
            {navItems
              .filter((i) => i.group === group)
              .map((item) => (
                <Tooltip key={item.path} title={expanded ? "" : item.label} placement="right">
                  <ListItemButton
                    component={NavLink}
                    to={item.path}
                    end={item.path === "/" || item.path === "/documents"}
                    aria-label={item.label}
                    onClick={overlay ? onClose : undefined}
                    sx={{
                      pl: "13px",
                      borderLeft: "3px solid transparent",
                      "&.active": {
                        bgcolor: tokens.yellowTint,
                        borderLeftColor: tokens.yellowEdge,
                        "& .MuiListItemText-primary": { fontWeight: 600 },
                        "& .MuiListItemIcon-root": { color: tokens.charcoal },
                      },
                    }}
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
