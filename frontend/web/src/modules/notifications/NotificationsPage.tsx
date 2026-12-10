import { Button, List, Paper, Skeleton, Stack, Tab, TablePagination, Tabs, Typography } from "@mui/material";
import { useState } from "react";
import { useSearchParams } from "react-router";

import { ProblemAlert } from "@/shared/components/ProblemAlert";

import { useMarkAllRead, useNotifications } from "./api";
import { NotificationItem } from "./components/NotificationItem";
import { useOpenNotification } from "./useOpenNotification";

const PAGE_SIZE = 50; // server page size (StandardPagination)

/** All my notifications: unread first tab, everything on the second. */
export function NotificationsPage() {
  const [params, setParams] = useSearchParams();
  const unreadOnly = params.get("tab") !== "all";
  const [page, setPage] = useState(1);
  const query = useNotifications(unreadOnly, page);
  const markAll = useMarkAllRead();
  const openNotification = useOpenNotification();
  const data = query.data;

  return (
    <Stack spacing={2}>
      <Stack direction="row" alignItems="center" justifyContent="space-between">
        <Typography variant="h1">Notifications</Typography>
        <Button variant="outlined" disabled={markAll.isPending} onClick={() => markAll.mutate()}>
          Mark all as read
        </Button>
      </Stack>
      <Tabs
        value={unreadOnly ? "unread" : "all"}
        onChange={(_, value: string) => {
          setPage(1);
          setParams(value === "all" ? { tab: "all" } : {});
        }}
        aria-label="Notification lists"
      >
        <Tab value="unread" label="Unread" />
        <Tab value="all" label="All" />
      </Tabs>
      <ProblemAlert error={query.error ?? markAll.error} />
      {query.isLoading && <Skeleton variant="rounded" height={200} />}
      {data && (
        <Paper>
          {data.results.length === 0 ? (
            <Typography color="text.secondary" sx={{ p: 4, textAlign: "center" }}>
              {unreadOnly ? "You are all caught up." : "You have no notifications."}
            </Typography>
          ) : (
            <List disablePadding aria-label="Notifications">
              {data.results.map((n) => (
                <NotificationItem key={n.id} notification={n} onOpen={openNotification} />
              ))}
            </List>
          )}
          {data.count > PAGE_SIZE && (
            <TablePagination
              component="div"
              count={data.count}
              page={page - 1}
              rowsPerPage={PAGE_SIZE}
              rowsPerPageOptions={[PAGE_SIZE]}
              onPageChange={(_, next) => setPage(next + 1)}
            />
          )}
        </Paper>
      )}
    </Stack>
  );
}
