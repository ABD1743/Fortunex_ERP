import {
  Alert,
  Button,
  FormControlLabel,
  MenuItem,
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
  TextField,
  Typography,
} from "@mui/material";
import { useState } from "react";

import { ProblemAlert } from "@/shared/components/ProblemAlert";

import {
  useAiSettings,
  useAiStatus,
  useBusinessRules,
  usePolicies,
  useUpdateAiSettings,
  useUpdatePolicy,
  useUpdateRule,
} from "./api";
import { useAccess } from "@/shared/hooks/access";

import { MutationProblem } from "./components/Findings";
import { docTypeLabel, formatMoney } from "./format";
import type { AutomationPolicy, BusinessRule, CompanySetting, Level } from "./types";

/** Automation control for one company (changes need ai.manage_automation and rules.manage_settings). */
export function AutomationSettingsPage() {
  const settings = useAiSettings();
  const policies = usePolicies();
  const rules = useBusinessRules();
  const { can } = useAccess();
  const readOnly = !can("ai.manage_automation") && !can("rules.manage_settings");
  return (
    <Stack spacing={2}>
      <Typography variant="h1">AI automation</Typography>
      <Alert severity="info">
        AI only prepares drafts. A person reviews every draft, and nothing is saved to the ERP before it is approved.
      </Alert>
      {readOnly && <Alert severity="warning">You can read these settings. Only Management can change them.</Alert>}
      <ProblemAlert error={settings.error ?? policies.error ?? rules.error} />
      {settings.isLoading && <Skeleton variant="rounded" height={160} />}
      {settings.data && (
        <GeneralSettings
          key={`${settings.data.row_version}:${settings.data.monthly_budget_usd}`}
          setting={settings.data}
        />
      )}
      {policies.data && <Policies rows={policies.data} />}
      {rules.data && <Rules rows={rules.data} />}
    </Stack>
  );
}

function GeneralSettings({ setting }: { setting: CompanySetting }) {
  const status = useAiStatus();
  const update = useUpdateAiSettings();
  const { can } = useAccess();
  const savedBudget = setting.monthly_budget_usd ?? "";
  const [enabled, setEnabled] = useState(setting.ai_enabled);
  const [budget, setBudget] = useState(savedBudget);
  const budgetValid = budget.trim() === "" || Number(budget) >= 0;
  const changed = enabled !== setting.ai_enabled || budget.trim() !== savedBudget;
  return (
    <Paper sx={{ p: 2 }}>
      <Stack spacing={2} alignItems="flex-start">
        <Typography variant="h2">Company</Typography>
        <FormControlLabel
          control={<Switch checked={enabled} onChange={(event) => setEnabled(event.target.checked)} />}
          label="Read documents automatically"
        />
        <TextField
          label="Monthly AI budget (USD)"
          value={budget}
          error={!budgetValid}
          helperText="Empty uses the default. Only AI model calls count; layout readers are free."
          onChange={(event) => setBudget(event.target.value)}
        />
        {status.data && (
          <Typography variant="body2" color="text.secondary">
            Model: {status.data.provider === "none" ? "not connected" : status.data.model} · spent this month{" "}
            {formatMoney(Number(status.data.spent_usd), "USD")} of {formatMoney(Number(status.data.budget_usd), "USD")}
          </Typography>
        )}
        <MutationProblem error={update.error} />
        <Button
          variant="contained"
          disabled={!changed || !budgetValid || update.isPending || !can("ai.manage_automation")}
          onClick={() =>
            update.mutate({
              row_version: setting.row_version,
              ai_enabled: enabled,
              monthly_budget_usd: budget.trim() || null,
            })
          }
        >
          Save
        </Button>
      </Stack>
    </Paper>
  );
}

function Policies({ rows }: { rows: AutomationPolicy[] }) {
  const update = useUpdatePolicy();
  const { can } = useAccess();
  const locked = update.isPending || !can("ai.manage_automation");
  return (
    <Paper>
      <Typography variant="h2" sx={{ p: 2, pb: 1 }}>
        Document types
      </Typography>
      <MutationProblem error={update.error} />
      <TableContainer>
        <Table size="small" aria-label="Automation by document type">
          <TableHead>
            <TableRow>
              <TableCell>Type</TableCell>
              <TableCell>Automation</TableCell>
              <TableCell>High from (%)</TableCell>
              <TableCell>Check from (%)</TableCell>
              <TableCell>Saves into the ERP</TableCell>
              <TableCell />
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((policy) => (
              <PolicyRow
                key={`${policy.doc_type}:${policy.level}:${policy.green_threshold}:${policy.amber_threshold}`}
                policy={policy}
                busy={locked}
                onSave={(next) => update.mutate({ doc_type: policy.doc_type, note: policy.note, ...next })}
              />
            ))}
          </TableBody>
        </Table>
      </TableContainer>
    </Paper>
  );
}

function PolicyRow({
  policy,
  busy,
  onSave,
}: {
  policy: AutomationPolicy;
  busy: boolean;
  onSave: (next: { level: Level; green_threshold: number; amber_threshold: number }) => void;
}) {
  const [level, setLevel] = useState<Level>(policy.level);
  const [greenText, setGreen] = useState(String(policy.green_threshold));
  const [amberText, setAmber] = useState(String(policy.amber_threshold));
  const green = Number(greenText);
  const amber = Number(amberText);
  const valid = Number.isInteger(green) && Number.isInteger(amber) && amber >= 1 && amber < green && green <= 100;
  const changed = level !== policy.level || green !== policy.green_threshold || amber !== policy.amber_threshold;
  const name = docTypeLabel(policy.doc_type);
  return (
    <TableRow>
      <TableCell>{name}</TableCell>
      <TableCell>
        <TextField
          select
          size="small"
          variant="standard"
          value={level}
          onChange={(event) => setLevel(event.target.value as Level)}
          slotProps={{ htmlInput: { "aria-label": `${name} automation` } }}
        >
          <MenuItem value="L0">Off</MenuItem>
          <MenuItem value="L2">Draft for review</MenuItem>
        </TextField>
      </TableCell>
      <TableCell>
        <TextField
          size="small"
          variant="standard"
          value={greenText}
          error={!valid}
          onChange={(event) => setGreen(event.target.value)}
          slotProps={{ htmlInput: { "aria-label": `${name} high from` } }}
          sx={{ width: 64 }}
        />
      </TableCell>
      <TableCell>
        <TextField
          size="small"
          variant="standard"
          value={amberText}
          error={!valid}
          onChange={(event) => setAmber(event.target.value)}
          slotProps={{ htmlInput: { "aria-label": `${name} check from` } }}
          sx={{ width: 64 }}
        />
      </TableCell>
      <TableCell>{policy.has_target ? "Yes, after approval" : "Not yet"}</TableCell>
      <TableCell align="right">
        <Button
          size="small"
          aria-label={`Save ${name}`}
          disabled={!changed || !valid || busy}
          onClick={() => onSave({ level, green_threshold: green, amber_threshold: amber })}
        >
          Save
        </Button>
      </TableCell>
    </TableRow>
  );
}

function Rules({ rows }: { rows: BusinessRule[] }) {
  const update = useUpdateRule();
  const { can } = useAccess();
  const locked = update.isPending || !can("rules.manage_settings");
  return (
    <Paper>
      <Typography variant="h2" sx={{ p: 2, pb: 1 }}>
        Business rules
      </Typography>
      <MutationProblem error={update.error} />
      <TableContainer>
        <Table size="small" aria-label="Business rules">
          <TableHead>
            <TableRow>
              <TableCell>Rule</TableCell>
              <TableCell>Effect</TableCell>
              <TableCell>Limits</TableCell>
              <TableCell>On</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((rule) => (
              <TableRow key={rule.code}>
                <TableCell>
                  {rule.description}
                  <Typography variant="caption" color="text.secondary" component="div">
                    {rule.code}
                  </Typography>
                </TableCell>
                <TableCell>{rule.severity === "ERROR" ? "Blocks approval" : "Warning"}</TableCell>
                <TableCell>
                  <RuleLimits
                    key={JSON.stringify(rule.params)}
                    rule={rule}
                    busy={locked}
                    onSave={(params) =>
                      update.mutate({ code: rule.code, enabled: rule.enabled, params, note: rule.note })
                    }
                  />
                </TableCell>
                <TableCell>
                  <Switch
                    size="small"
                    checked={rule.enabled}
                    disabled={rule.locked || locked}
                    slotProps={{ input: { "aria-label": `${rule.code} on` } }}
                    onChange={(event) =>
                      update.mutate({
                        code: rule.code,
                        enabled: event.target.checked,
                        params: rule.params,
                        note: rule.note,
                      })
                    }
                  />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
    </Paper>
  );
}

/** The rule's numeric parameters (tolerances, minimum match scores). */
function RuleLimits({
  rule,
  busy,
  onSave,
}: {
  rule: BusinessRule;
  busy: boolean;
  onSave: (params: Record<string, unknown>) => void;
}) {
  const [texts, setTexts] = useState<Record<string, string>>({});
  const numeric = Object.entries(rule.params).filter((e): e is [string, number] => typeof e[1] === "number");
  if (numeric.length === 0) return <>—</>;
  const changed = numeric.filter(([name, value]) => texts[name] !== undefined && Number(texts[name]) !== value);
  const valid = Object.values(texts).every((text) => text.trim() !== "" && Number(text) >= 0);
  return (
    <Stack direction="row" spacing={2} alignItems="flex-end">
      {numeric.map(([name, value]) => (
        <TextField
          key={name}
          size="small"
          variant="standard"
          label={name.replace(/_/g, " ")}
          value={texts[name] ?? String(value)}
          onChange={(event) => setTexts((current) => ({ ...current, [name]: event.target.value }))}
          slotProps={{ htmlInput: { "aria-label": `${rule.code} ${name}` } }}
          sx={{ width: 120 }}
        />
      ))}
      {(changed.length > 0 || !valid) && (
        <Button
          size="small"
          disabled={!valid || busy}
          onClick={() =>
            onSave({ ...rule.params, ...Object.fromEntries(changed.map(([name]) => [name, Number(texts[name])])) })
          }
        >
          Save
        </Button>
      )}
    </Stack>
  );
}
