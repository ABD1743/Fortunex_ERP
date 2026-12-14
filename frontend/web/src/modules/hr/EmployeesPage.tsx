import {
  Alert,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  Paper,
  Skeleton,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { useEffect, useState } from "react";

import { formatDate } from "@/modules/masters/format";
import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useAccess } from "@/shared/hooks/access";

import { type Employee, EMPLOYEES_PER_PAGE, type SignInState, useDepartments, useEmployees, useIssueFirstPassword } from "./api";

/** Columns a narrow screen leaves out. */
const WIDE = { display: { xs: "none", md: "table-cell" } };
const WIDEST = { display: { xs: "none", lg: "table-cell" } };

const SIGN_IN: Record<SignInState, { label: string; color: "default" | "success" | "warning" | "error" | "info" }> = {
  NO_LOGIN: { label: "No login", color: "default" },
  NO_PASSWORD: { label: "No password yet", color: "warning" },
  FIRST_PASSWORD: { label: "First password given", color: "info" },
  FIRST_PASSWORD_OVER: { label: "First password run out", color: "error" },
  READY: { label: "Can sign in", color: "success" },
  DISABLED: { label: "Login disabled", color: "error" },
};

function FirstPasswordDialog({ employee, onClose }: { employee: Employee; onClose: () => void }) {
  const issue = useIssueFirstPassword();
  const made = issue.data;
  return (
    <Dialog open onClose={made ? undefined : onClose} fullWidth maxWidth="xs">
      <DialogTitle>{made ? "First password" : "Make a new first password?"}</DialogTitle>
      <DialogContent>
        <Stack spacing={2}>
          {made ? (
            <>
              <Typography>
                {employee.full_name} signs in with <strong>{made.sign_in_name}</strong> and
              </Typography>
              <Typography
                component="code"
                sx={{ fontFamily: "Consolas, monospace", fontSize: 20, userSelect: "all", overflowWrap: "anywhere" }}
              >
                {made.password}
              </Typography>
              <Alert severity="warning">
                It is shown only now. Give it to this person only. It works until {formatDate(made.valid_until)}, once, to choose
                their own password.
              </Alert>
            </>
          ) : (
            <Typography>
              The present password of {employee.full_name} stops working at once, and they are signed out everywhere. They are told that
              you did this.
            </Typography>
          )}
          <ProblemAlert error={issue.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        {made ? (
          <Button variant="contained" onClick={onClose}>
            Done
          </Button>
        ) : (
          <>
            <Button onClick={onClose}>Cancel</Button>
            <Button variant="contained" disabled={issue.isPending} onClick={() => issue.mutate(employee.id)}>
              Make password
            </Button>
          </>
        )}
      </DialogActions>
    </Dialog>
  );
}

/** Who works here, and who can sign in. Entered from HR's list; IT hands out first passwords. */
export function EmployeesPage() {
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState({ search: "", department: "", login: "" });
  const [page, setPage] = useState(1);
  const [chosen, setChosen] = useState<Employee | null>(null);
  const mayIssue = useAccess().can("hr.issue_passwords");
  const departments = useDepartments();
  const query = useEmployees(filters, page);

  const filter = (change: Partial<typeof filters>) => {
    setFilters((old) => ({ ...old, ...change }));
    setPage(1);
  };
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setFilters((old) => (old.search === search ? old : { ...old, search }));
      setPage(1);
    }, 400);
    return () => window.clearTimeout(timer);
  }, [search]);

  return (
    <Stack spacing={2}>
      <Typography variant="h1">Employees</Typography>
      <Paper sx={{ p: 2 }}>
        <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
          <TextField
            label="Search"
            placeholder="Name, employee ID, e-mail or position"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            sx={{ flexGrow: 1 }}
          />
          <TextField
            select
            label="Department"
            value={filters.department}
            onChange={(e) => filter({ department: e.target.value })}
            sx={{ minWidth: 220 }}
          >
            <MenuItem value="">All departments</MenuItem>
            {departments.data?.departments.map((name) => (
              <MenuItem key={name} value={name}>
                {name}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            select
            label="Login"
            value={filters.login}
            onChange={(e) => filter({ login: e.target.value })}
            sx={{ minWidth: 160 }}
          >
            <MenuItem value="">Everyone</MenuItem>
            <MenuItem value="yes">With a login</MenuItem>
            <MenuItem value="no">Without a login</MenuItem>
          </TextField>
        </Stack>
      </Paper>
      <ProblemAlert error={query.error ?? departments.error} />
      {query.isLoading && <Skeleton variant="rounded" height={240} />}
      {query.data && (
        <Paper>
          {query.data.results.length === 0 ? (
            <Typography color="text.secondary" sx={{ p: 4, textAlign: "center" }}>
              No employees match.
            </Typography>
          ) : (
            <TableContainer>
              <Table size="small" aria-label="Employees">
                <TableHead>
                  <TableRow>
                    <TableCell>ID</TableCell>
                    <TableCell>Name</TableCell>
                    <TableCell sx={WIDE}>Department</TableCell>
                    <TableCell sx={WIDE}>E-mail</TableCell>
                    <TableCell sx={WIDEST}>Reports to</TableCell>
                    <TableCell>Login</TableCell>
                    {mayIssue && <TableCell />}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {query.data.results.map((row) => (
                    <TableRow key={row.id} hover>
                      <TableCell>{row.employee_no}</TableCell>
                      <TableCell>
                        {row.full_name}
                        <Typography variant="body2" color="text.secondary">
                          {row.position}
                        </Typography>
                      </TableCell>
                      <TableCell sx={WIDE}>
                        {row.department}
                        {row.section && row.section !== row.department && (
                          <Typography variant="body2" color="text.secondary">
                            {row.section}
                          </Typography>
                        )}
                      </TableCell>
                      <TableCell sx={WIDE}>{row.work_email || "—"}</TableCell>
                      <TableCell sx={WIDEST}>{row.reports_to ?? "—"}</TableCell>
                      <TableCell>
                        <Chip size="small" {...SIGN_IN[row.sign_in]} />
                      </TableCell>
                      {mayIssue && (
                        <TableCell align="right">
                          {!row.is_me && row.sign_in !== "NO_LOGIN" && row.sign_in !== "DISABLED" && (
                            <Button size="small" sx={{ whiteSpace: "nowrap" }} onClick={() => setChosen(row)} aria-label={`New first password for ${row.full_name}`}>
                              New password
                            </Button>
                          )}
                        </TableCell>
                      )}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
          <TablePagination
            component="div"
            count={query.data.count}
            page={page - 1}
            rowsPerPage={EMPLOYEES_PER_PAGE}
            rowsPerPageOptions={[EMPLOYEES_PER_PAGE]}
            onPageChange={(_, next) => setPage(next + 1)}
          />
        </Paper>
      )}
      {chosen && <FirstPasswordDialog employee={chosen} onClose={() => setChosen(null)} />}
    </Stack>
  );
}
