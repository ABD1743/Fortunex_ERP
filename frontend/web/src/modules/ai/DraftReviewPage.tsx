import { Alert, Box, Button, Grid, Link, Paper, Skeleton, Stack, Typography } from "@mui/material";
import { useMemo, useState } from "react";
import { Link as RouterLink, useParams } from "react-router";

import { VersionText } from "@/modules/documents/components/VersionText";
import { ProblemAlert } from "@/shared/components/ProblemAlert";

import { useCorrectDraft, useDraft, useRecheckDraft, useSubmitDraft } from "./api";
import { collectChanges, type NewLine } from "./changes";
import { BandChip, DraftStatusChip } from "./components/Chips";
import { Findings, MutationProblem, StatusAlert } from "./components/Findings";
import { HeaderFields } from "./components/HeaderFields";
import { LinesTable } from "./components/LinesTable";
import { AddLineDialog, RejectDialog } from "./components/ReviewDialogs";
import { docTypeLabel, engineLabel, formatMoney, formatNumber } from "./format";
import type { DraftDetail } from "./types";

/** Computed by the server from the lines; shown as totals, never edited. */
const DERIVED = new Set(["total_quantity", "total_amount"]);

/** Human review of one AI draft: compare with the document, correct, then send for approval or reject. */
export function DraftReviewPage() {
  const { draftId = "" } = useParams();
  const query = useDraft(draftId);
  if (query.isLoading) return <Skeleton variant="rounded" height={320} />;
  if (!query.data) return <ProblemAlert error={query.error} />;
  // A saved draft comes back with a new row version: the view restarts without unsaved corrections.
  return <DraftView key={`${query.data.id}:${query.data.row_version}`} draft={query.data} />;
}

function DraftView({ draft }: { draft: DraftDetail }) {
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [removed, setRemoved] = useState<Set<string>>(new Set());
  const [added, setAdded] = useState<NewLine[]>([]);
  const [dialog, setDialog] = useState<"reject" | "line" | null>(null);
  const correct = useCorrectDraft(draft.id);
  const recheck = useRecheckDraft(draft.id);
  const submit = useSubmitDraft(draft.id);

  const fields = useMemo(() => new Map(draft.fields.map((f) => [f.path, f])), [draft.fields]);
  const header = draft.fields.filter((f) => !f.path.startsWith("lines.") && !DERIVED.has(f.path));
  const editable = draft.status === "READY_FOR_REVIEW" && draft.can_review;
  const { changes, invalid } = collectChanges(edits, removed, added, fields);
  const dirty = changes.length > 0 || invalid;
  const busy = correct.isPending || recheck.isPending || submit.isPending;

  const edit = (path: string, text: string) => setEdits((current) => ({ ...current, [path]: text }));
  const toggleRemove = (key: string) =>
    setRemoved((current) => {
      const next = new Set(current);
      if (!next.delete(key)) next.add(key);
      return next;
    });
  const discard = () => {
    setEdits({});
    setRemoved(new Set());
    setAdded([]);
  };

  return (
    <Stack spacing={2}>
      <Stack direction={{ xs: "column", md: "row" }} justifyContent="space-between" spacing={1}>
        <Box>
          <Typography variant="body2">
            <Link component={RouterLink} to="/ai/inbox" underline="hover">
              Document Inbox
            </Link>
          </Typography>
          <Typography variant="h1">{draft.title}</Typography>
          <Stack direction="row" spacing={1} alignItems="center" useFlexGap sx={{ mt: 1, flexWrap: "wrap" }}>
            <DraftStatusChip status={draft.status} />
            <BandChip band={draft.band} confidence={Number(draft.confidence)} />
            <Typography variant="body2" color="text.secondary">
              {docTypeLabel(draft.doc_type)} · {engineLabel(draft.engine, draft.reader)} ·{" "}
              <Link component={RouterLink} to={`/documents/${draft.document_id}`} underline="hover">
                {draft.file_name}
              </Link>{" "}
              · {draft.business_team?.name ?? "No team yet"}
            </Typography>
          </Stack>
        </Box>
        {editable && dirty && (
          <Stack direction="row" spacing={1} alignItems="flex-start">
            <Button variant="outlined" color="inherit" disabled={busy} onClick={discard}>
              Discard
            </Button>
            <Button
              variant="contained"
              disabled={busy || invalid}
              onClick={() => correct.mutate({ row_version: draft.row_version, changes })}
            >
              Save corrections ({changes.length})
            </Button>
          </Stack>
        )}
        {editable && !dirty && (
          <Stack direction="row" spacing={1} alignItems="flex-start">
            <Button variant="outlined" color="error" disabled={busy} onClick={() => setDialog("reject")}>
              Reject
            </Button>
            <Button variant="outlined" disabled={busy} onClick={() => recheck.mutate(draft.row_version)}>
              Check again
            </Button>
            <Button
              variant="contained"
              disabled={busy || draft.blocking || !draft.target}
              onClick={() => submit.mutate(draft.row_version)}
            >
              Send for approval
            </Button>
          </Stack>
        )}
      </Stack>

      <MutationProblem error={correct.error ?? recheck.error ?? submit.error} />
      {draft.status === "READY_FOR_REVIEW" && !draft.can_review && (
        <Alert severity="info">You can read this draft. Its team corrects it and sends it for approval.</Alert>
      )}
      <StatusAlert draft={draft} />
      <Findings
        draft={draft}
        onConfirm={
          editable && !dirty && !busy
            ? (path) => correct.mutate({ row_version: draft.row_version, changes: [{ op: "confirm", path }] })
            : undefined
        }
      />

      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 7 }}>
          <Paper>
            <Typography variant="h2" sx={{ p: 2, pb: 1 }}>
              Order
            </Typography>
            <HeaderFields draft={draft} rows={header} editable={editable} edits={edits} onEdit={edit} />
          </Paper>
        </Grid>
        <Grid size={{ xs: 12, lg: 5 }}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h2" gutterBottom>
              Document
            </Typography>
            <VersionText versionId={draft.version_id} maxHeight={640} maxRows={200} />
          </Paper>
        </Grid>
      </Grid>

      <Paper>
        <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ p: 2, pb: 1 }}>
          <Typography variant="h2">Lines</Typography>
          {editable && <Button onClick={() => setDialog("line")}>Add line</Button>}
        </Stack>
        <LinesTable
          draft={draft}
          fields={fields}
          editable={editable}
          edits={edits}
          removed={removed}
          onEdit={edit}
          onToggleRemove={toggleRemove}
        />
        {added.map((line, n) => (
          <Typography key={n} variant="body2" color="primary" sx={{ px: 2, pt: 1 }}>
            New line: {line.style} · {line.color_name} ·{" "}
            {Object.entries(line.sizes)
              .map(([size, qty]) => `${size} ${qty}`)
              .join(", ")}{" "}
            · {formatMoney(line.unit_price, draft.currency)}
          </Typography>
        ))}
        <Stack direction="row" spacing={3} justifyContent="flex-end" sx={{ p: 2 }}>
          <Typography>
            Total quantity <b>{formatNumber(draft.total_quantity)}</b>
          </Typography>
          <Typography>
            Total amount <b>{formatMoney(draft.total_amount, draft.currency)}</b>
          </Typography>
        </Stack>
        {dirty && (
          <Typography variant="body2" color="text.secondary" sx={{ px: 2, pb: 2, textAlign: "right" }}>
            Totals and checks are updated when you save your corrections.
          </Typography>
        )}
      </Paper>

      {dialog === "reject" && <RejectDialog draft={draft} onClose={() => setDialog(null)} />}
      {dialog === "line" && (
        <AddLineDialog
          onClose={() => setDialog(null)}
          onAdd={(line) => {
            setAdded((current) => [...current, line]);
            setDialog(null);
          }}
        />
      )}
    </Stack>
  );
}
