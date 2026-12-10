import { Box, ListItemButton, ListItemText, Typography } from "@mui/material";

import { timeAgo } from "../format";
import type { AppNotification } from "../types";

/** One notification row: unread ones are bold with a blue dot. */
export function NotificationItem({
  notification,
  onOpen,
  dense = false,
}: {
  notification: AppNotification;
  onOpen: (notification: AppNotification) => void;
  dense?: boolean;
}) {
  const unread = !notification.is_read;
  return (
    <ListItemButton
      onClick={() => onOpen(notification)}
      alignItems="flex-start"
      dense={dense}
      aria-label={`${unread ? "Unread: " : ""}${notification.title}`}
      sx={{ gap: 1.5 }}
    >
      <Box
        aria-hidden
        sx={{
          mt: 0.9,
          width: 8,
          height: 8,
          flexShrink: 0,
          borderRadius: "50%",
          bgcolor: unread ? "primary.main" : "transparent",
        }}
      />
      <ListItemText
        primary={notification.title}
        slotProps={{ primary: { fontWeight: unread ? 600 : 400, variant: "body2" } }}
        secondary={
          <>
            {notification.body && (
              <Typography
                component="span"
                variant="body2"
                color="text.secondary"
                sx={{ display: "-webkit-box", WebkitLineClamp: dense ? 2 : 4, WebkitBoxOrient: "vertical", overflow: "hidden", whiteSpace: "pre-line" }}
              >
                {notification.body}
              </Typography>
            )}
            <Typography component="span" variant="caption" color="text.secondary" display="block">
              {timeAgo(notification.created_at)}
            </Typography>
          </>
        }
      />
    </ListItemButton>
  );
}
