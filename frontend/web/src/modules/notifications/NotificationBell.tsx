import NotificationsOutlined from "@mui/icons-material/NotificationsOutlined";
import SettingsOutlined from "@mui/icons-material/SettingsOutlined";
import {
  Badge,
  Box,
  Button,
  Divider,
  IconButton,
  Link,
  List,
  Popover,
  Skeleton,
  Stack,
  Tooltip,
  Typography,
} from "@mui/material";
import { useState } from "react";
import { Link as RouterLink } from "react-router";

import { ProblemAlert } from "@/shared/components/ProblemAlert";

import { useLatestNotifications, useMarkAllRead, useNotificationSummary } from "./api";
import { NotificationItem } from "./components/NotificationItem";
import { badgeText } from "./format";
import { useOpenNotification } from "./useOpenNotification";

/** Bell in the top bar: unread badge and a panel with the newest notifications. */
export function NotificationBell() {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const open = Boolean(anchor);
  const summary = useNotificationSummary();
  const latest = useLatestNotifications(open);
  const markAll = useMarkAllRead();
  const close = () => setAnchor(null);
  const openNotification = useOpenNotification(close);
  const unread = summary.data?.unread ?? 0;

  return (
    <>
      <Tooltip title={unread ? `${unread} unread notification${unread === 1 ? "" : "s"}` : "Notifications"}>
        <IconButton
          color="inherit"
          onClick={(e) => setAnchor(e.currentTarget)}
          aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        >
          <Badge badgeContent={unread ? badgeText(unread) : 0} color="error" max={999}>
            <NotificationsOutlined />
          </Badge>
        </IconButton>
      </Tooltip>
      <Popover
        open={open}
        anchorEl={anchor}
        onClose={close}
        anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
        transformOrigin={{ vertical: "top", horizontal: "right" }}
        slotProps={{ paper: { sx: { width: 380, maxWidth: "calc(100vw - 16px)" } } }}
      >
        <Stack direction="row" alignItems="center" sx={{ px: 2, py: 1 }}>
          <Typography variant="subtitle1" fontWeight={600} sx={{ flexGrow: 1 }}>
            Notifications
          </Typography>
          <Button size="small" disabled={!unread || markAll.isPending} onClick={() => markAll.mutate()}>
            Mark all as read
          </Button>
          <Tooltip title="Notification settings">
            <IconButton size="small" component={RouterLink} to="/settings/notifications" onClick={close} aria-label="Notification settings">
              <SettingsOutlined fontSize="small" />
            </IconButton>
          </Tooltip>
        </Stack>
        <Divider />
        <Box sx={{ maxHeight: 440, overflowY: "auto" }}>
          <ProblemAlert error={latest.error} />
          {latest.isLoading && <Skeleton variant="rectangular" height={120} sx={{ m: 2 }} />}
          {latest.data && latest.data.results.length === 0 && (
            <Typography color="text.secondary" sx={{ p: 3, textAlign: "center" }}>
              You have no notifications.
            </Typography>
          )}
          {latest.data && latest.data.results.length > 0 && (
            <List dense disablePadding aria-label="Latest notifications">
              {latest.data.results.map((n) => (
                <NotificationItem key={n.id} notification={n} onOpen={openNotification} dense />
              ))}
            </List>
          )}
        </Box>
        <Divider />
        <Box sx={{ px: 2, py: 1, textAlign: "center" }}>
          <Link component={RouterLink} to="/notifications" onClick={close} underline="hover">
            See all notifications
          </Link>
        </Box>
      </Popover>
    </>
  );
}
