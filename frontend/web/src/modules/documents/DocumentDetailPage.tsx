import ArchiveOutlined from "@mui/icons-material/ArchiveOutlined";
import DownloadOutlined from "@mui/icons-material/DownloadOutlined";
import ReplayOutlined from "@mui/icons-material/ReplayOutlined";
import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  Grid,
  Link,
  MenuItem,
  Paper,
  Skeleton,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { useState } from "react";
import { Link as RouterLink, useParams } from "react-router";

import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useAccess, useTeamChoices } from "@/shared/hooks/access";
import { useCompany } from "@/shared/hooks/companyContext";

import {
  useArchiveDocument,
  useDocument,
  useDocumentTypes,
  useDownload,
  useNewVersion,
  useRetryVersion,
  useUpdateDocument,
} from "./api";
import { DropZone } from "./components/DropZone";
import { StatusChip } from "./components/StatusChip";
import { VersionText } from "./components/VersionText";
import { formatBytes, formatDateTime, percent, referenceLabel } from "./format";
import type { DocumentDetail, DocumentVersion } from "./types";

export function DocumentDetailPage() {
  const { documentId = "" } = useParams();
  const query = useDocument(documentId);
  const document = query.data;

  if (query.isLoading) return <Skeleton variant="rounded" height={320} />;
  if (!document) return <ProblemAlert error={query.error} />;
  return <DocumentView document={document} />;
}

function DocumentView({ document }: { document: DocumentDetail }) {
  const current = document.versions.find((v) => v.id === document.current_version?.id) ?? document.versions[0];
  const archived = document.status === "ARCHIVED";
  const mayChange = document.allowed_actions.includes("change");
  const { me } = useCompany();
  const { can } = useAccess();
  const mayRetry = can("documents.manage") || current?.uploaded_by_id === me?.id;
  const archive = useArchiveDocument(document.id);
  const download = useDownload();
  const retry = useRetryVersion(document.id);
  const [newVersionOpen, setNewVersionOpen] = useState(false);

  return (
    <Stack spacing={2}>
      <Stack direction={{ xs: "column", md: "row" }} justifyContent="space-between" spacing={1}>
        <Box>
          <Typography variant="body2">
            <Link component={RouterLink} to="/documents" underline="hover">
              Documents
            </Link>
          </Typography>
          <Typography variant="h1">{document.title}</Typography>
          <Stack direction="row" spacing={1} sx={{ mt: 1 }} alignItems="center">
            {current && <StatusChip status={current.status} />}
            {archived && <Chip size="small" label="Archived" />}
            <Typography variant="body2" color="text.secondary">
              Version {document.current_version?.version_no ?? "—"} of {document.version_count}
            </Typography>
          </Stack>
        </Box>
        <Stack direction="row" spacing={1} alignItems="flex-start">
          {current && (
            <Button
              variant="contained"
              startIcon={<DownloadOutlined />}
              disabled={current.scan_status !== "CLEAN" || download.isPending}
              onClick={() => download.mutate(current.id)}
            >
              Download
            </Button>
          )}
          {mayChange && (
            <Button variant="outlined" onClick={() => setNewVersionOpen(true)}>
              New version
            </Button>
          )}
          {mayChange && (
            <Button
              variant="outlined"
              color="inherit"
              startIcon={<ArchiveOutlined />}
              disabled={archive.isPending}
              onClick={() => archive.mutate(document.row_version)}
            >
              Archive
            </Button>
          )}
        </Stack>
      </Stack>
      <ProblemAlert error={download.error ?? archive.error ?? retry.error} />
      {current?.status === "NEEDS_REVIEW" && <ReviewAlert version={current} />}
      {current?.status === "INFECTED" && (
        <Alert severity="error">
          This file contains malware. It is locked and cannot be opened. Tell IT where it came from.
        </Alert>
      )}
      {current?.status === "FAILED" && (
        <Alert
          severity="error"
          action={
            mayRetry && (
              <Button color="inherit" startIcon={<ReplayOutlined />} disabled={retry.isPending} onClick={() => retry.mutate(current.id)}>
                Try again
              </Button>
            )
          }
        >
          {current.status_reason || "Processing failed."}
        </Alert>
      )}
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 5 }}>
          <Properties document={document} version={current} />
        </Grid>
        <Grid size={{ xs: 12, md: 7 }}>{current && <TextPanel version={current} />}</Grid>
      </Grid>
      <Versions document={document} onDownload={(id) => download.mutate(id)} />
      <NewVersionDialog documentId={document.id} open={newVersionOpen} onClose={() => setNewVersionOpen(false)} />
    </Stack>
  );
}

function ReviewAlert({ version }: { version: DocumentVersion }) {
  const duplicate = version.possible_duplicate_of;
  return (
    <Alert severity="warning">
      {duplicate ? (
        <>
          This may be a duplicate of{" "}
          <Link component={RouterLink} to={`/documents/${duplicate.document_id}`}>
            {duplicate.document_title}
          </Link>
          . Check it, then confirm the type below to mark it reviewed.
        </>
      ) : (
        // A duplicate in another team's documents is said in the reason, without naming it.
        <>{version.status_reason || "The type could not be recognised with confidence. Choose the type below."}</>
      )}
    </Alert>
  );
}

function Properties({ document, version }: { document: DocumentDetail; version: DocumentVersion | undefined }) {
  const types = useDocumentTypes();
  const update = useUpdateDocument(document.id);
  const [type, setType] = useState(document.doc_type ?? "");
  const [title, setTitle] = useState(document.title);
  const mayChange = document.allowed_actions.includes("change");
  const needsReview = version?.status === "NEEDS_REVIEW";
  const candidates = version?.classification.candidates ?? [];

  return (
    <Paper sx={{ p: 2 }}>
      <Stack spacing={2}>
        <Typography variant="h2">Properties</Typography>
        <TextField
          label="Title"
          value={title}
          disabled={!mayChange}
          onChange={(event) => setTitle(event.target.value)}
          onBlur={() => {
            if (title.trim() && title !== document.title) update.mutate({ row_version: document.row_version, title });
          }}
          slotProps={{ htmlInput: { maxLength: 200 } }}
        />
        <Stack direction="row" spacing={1} alignItems="flex-start">
          <TextField
            select
            fullWidth
            label="Document type"
            value={type}
            disabled={!mayChange}
            onChange={(event) => setType(event.target.value)}
            helperText={
              document.type_source === "USER"
                ? "Chosen by a person"
                : document.type_source === "RULES"
                  ? `Recognised automatically (${percent(document.type_confidence)})`
                  : "Not typed yet"
            }
          >
            {(types.data ?? []).map((t) => (
              <MenuItem key={t.code} value={t.code}>
                {t.name}
              </MenuItem>
            ))}
          </TextField>
          <Button
            variant={needsReview ? "contained" : "outlined"}
            disabled={!mayChange || !type || update.isPending || (type === document.doc_type && !needsReview)}
            onClick={() => update.mutate({ row_version: document.row_version, doc_type: type })}
            sx={{ mt: 1 }}
          >
            {needsReview ? "Confirm" : "Save"}
          </Button>
        </Stack>
        <TeamField
          document={document}
          busy={update.isPending}
          onChange={(team) => update.mutate({ row_version: document.row_version, business_team_id: team })}
        />
        <ProblemAlert error={update.error} />
        {candidates.length > 0 && (
          <Box>
            <Typography variant="subtitle2">Why Fortunex suggested this</Typography>
            {candidates.map((c) => (
              <Typography key={c.doc_type} variant="body2" color="text.secondary">
                {types.data?.find((t) => t.code === c.doc_type)?.name ?? c.doc_type} · {Math.round(c.score * 100)}%
                {c.reasons.length > 0 && ` — ${c.reasons.join("; ")}`}
              </Typography>
            ))}
          </Box>
        )}
        <Divider />
        <Typography variant="subtitle2">References found</Typography>
        <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.5 }}>
          {document.references.length === 0 ? (
            <Typography variant="body2" color="text.secondary">
              None
            </Typography>
          ) : (
            document.references.map((r) => <Chip key={r} size="small" variant="outlined" label={referenceLabel(r)} />)
          )}
        </Box>
        {version && (
          <>
            <Divider />
            <Typography variant="body2">
              <b>File:</b> {version.original_name} · {version.kind} · {formatBytes(version.size_bytes)}
            </Typography>
            <Typography variant="body2">
              <b>Malware scan:</b> {version.scan_detail || version.scan_status}
            </Typography>
            {version.ocr_pages > 0 && (
              <Typography variant="body2">
                <b>OCR:</b> {version.ocr_pages} page{version.ocr_pages === 1 ? "" : "s"} read from images
              </Typography>
            )}
            {version.read_notes.map((note) => (
              <Typography key={note} variant="body2" color="text.secondary">
                {note}
              </Typography>
            ))}
          </>
        )}
      </Stack>
    </Paper>
  );
}

/** Who works on the document. Giving it to a team shows it to that team, and moves its AI drafts along. */
function TeamField({
  document,
  busy,
  onChange,
}: {
  document: DocumentDetail;
  busy: boolean;
  onChange: (team: string | null) => void;
}) {
  const { mine, choices } = useTeamChoices("documents.upload", "documents.manage");
  const current = document.business_team;
  const maySet = document.allowed_actions.includes("set_team");
  const options = current && !choices.some((t) => t.id === current.id) ? [current, ...choices] : choices;
  return (
    <TextField
      select
      label="Team"
      value={current?.id ?? ""}
      disabled={!maySet || busy}
      onChange={(event) => onChange(event.target.value || null)}
      helperText={
        current ? "This team sees the document" : "Seen only by the uploader and by people who work for every team"
      }
    >
      <MenuItem value="" disabled={mine.length > 0}>
        No team yet
      </MenuItem>
      {options.map((t) => (
        <MenuItem key={t.id} value={t.id}>
          {t.name}
        </MenuItem>
      ))}
    </TextField>
  );
}

function TextPanel({ version }: { version: DocumentVersion }) {
  const readable = version.scan_status === "CLEAN" && version.text_status === "DONE";
  return (
    <Paper sx={{ p: 2, height: "100%" }}>
      <Typography variant="h2" gutterBottom>
        Content
      </Typography>
      {!readable && (
        <Typography color="text.secondary">
          {version.text_status === "PENDING" ? "Reading the file…" : "No text could be read from this file."}
        </Typography>
      )}
      {readable && <VersionText versionId={version.id} maxHeight={480} />}
    </Paper>
  );
}

function Versions({ document, onDownload }: { document: DocumentDetail; onDownload: (id: string) => void }) {
  return (
    <Paper sx={{ p: 2 }}>
      <Typography variant="h2" gutterBottom>
        Versions
      </Typography>
      <Table size="small" aria-label="Versions">
        <TableHead>
          <TableRow>
            <TableCell>No.</TableCell>
            <TableCell>File</TableCell>
            <TableCell>Status</TableCell>
            <TableCell>Comment</TableCell>
            <TableCell>Received</TableCell>
            <TableCell />
          </TableRow>
        </TableHead>
        <TableBody>
          {document.versions.map((v) => (
            <TableRow key={v.id}>
              <TableCell>{v.version_no}</TableCell>
              <TableCell>
                {v.original_name}
                <Typography variant="body2" color="text.secondary">
                  {formatBytes(v.size_bytes)} · {v.source === "EMAIL" ? "e-mail" : v.source === "ARCHIVE" ? "from an archive" : "upload"}
                </Typography>
              </TableCell>
              <TableCell>
                <StatusChip status={v.status} />
              </TableCell>
              <TableCell>{v.comment}</TableCell>
              <TableCell>{formatDateTime(v.created_at)}</TableCell>
              <TableCell align="right">
                <Button
                  size="small"
                  aria-label={`Download version ${v.version_no}`}
                  disabled={v.scan_status !== "CLEAN"}
                  onClick={() => onDownload(v.id)}
                >
                  Download
                </Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Paper>
  );
}

function NewVersionDialog({ documentId, open, onClose }: { documentId: string; open: boolean; onClose: () => void }) {
  const upload = useNewVersion(documentId);
  const [file, setFile] = useState<File | null>(null);
  const [comment, setComment] = useState("");
  const result = upload.data;

  const close = () => {
    setFile(null);
    setComment("");
    upload.reset();
    onClose();
  };

  return (
    <Dialog open={open} onClose={close} fullWidth maxWidth="sm">
      <DialogTitle>New version</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <DropZone multiple={false} label={file ? file.name : "Drop the new file here"} onFiles={(files) => setFile(files[0] ?? null)} />
          <TextField
            label="What changed?"
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            slotProps={{ htmlInput: { maxLength: 500 } }}
          />
          <ProblemAlert error={upload.error} />
          {result && result.outcome !== "ACCEPTED" && <Alert severity="warning">{result.reason}</Alert>}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={close}>Cancel</Button>
        <Button
          variant="contained"
          disabled={!file || upload.isPending}
          onClick={() =>
            file &&
            upload.mutate(
              { file, comment },
              { onSuccess: (item) => item.outcome === "ACCEPTED" && close() },
            )
          }
        >
          Upload
        </Button>
      </DialogActions>
    </Dialog>
  );
}
