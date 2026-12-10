import LockOutlined from "@mui/icons-material/LockOutlined";
import {
  Alert,
  Paper,
  Skeleton,
  Stack,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from "@mui/material";

import { ProblemAlert } from "@/shared/components/ProblemAlert";

import { useNotificationPreferences, useSetEmailPreference } from "./api";
import { CATEGORY_LABEL } from "./format";

/** Which notifications also come by e-mail. The in-app inbox always receives everything. */
export function NotificationSettingsPage() {
  const query = useNotificationPreferences();
  const save = useSetEmailPreference();

  return (
    <Stack spacing={2}>
      <Typography variant="h1">Notification settings</Typography>
      <Alert severity="info">
        Every notification appears under the bell. Choose which ones are also sent to your e-mail. Escalations are always
        e-mailed, so an overdue approval is never missed.
      </Alert>
      <ProblemAlert error={query.error ?? save.error} />
      {query.isLoading && <Skeleton variant="rounded" height={200} />}
      {query.data && (
        <TableContainer component={Paper}>
          <Table size="small" aria-label="Notification settings">
            <TableHead>
              <TableRow>
                <TableCell>Notification</TableCell>
                <TableCell>Area</TableCell>
                <TableCell align="center">In the app</TableCell>
                <TableCell align="center">E-mail</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {query.data.map((p) => (
                <TableRow key={p.type_code} hover>
                  <TableCell>
                    <Typography fontWeight={600} variant="body2">
                      {p.type_label}
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      {p.description}
                    </Typography>
                  </TableCell>
                  <TableCell>{CATEGORY_LABEL[p.category]}</TableCell>
                  <TableCell align="center">
                    <Switch checked disabled slotProps={{ input: { "aria-label": `${p.type_label} in the app (always on)` } }} />
                  </TableCell>
                  <TableCell align="center">
                    {p.email_mandatory ? (
                      <Tooltip title="Always e-mailed">
                        <Stack direction="row" alignItems="center" justifyContent="center">
                          <Switch checked disabled slotProps={{ input: { "aria-label": `${p.type_label} by e-mail (required)` } }} />
                          <LockOutlined fontSize="small" color="action" />
                        </Stack>
                      </Tooltip>
                    ) : (
                      <Switch
                        checked={p.email}
                        disabled={save.isPending}
                        onChange={(_, checked) => save.mutate({ typeCode: p.type_code, email: checked })}
                        slotProps={{ input: { "aria-label": `${p.type_label} by e-mail` } }}
                      />
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Stack>
  );
}
