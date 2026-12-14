import DeleteOutline from "@mui/icons-material/DeleteOutline";
import {
  Alert,
  Box,
  Button,
  IconButton,
  LinearProgress,
  Link,
  List,
  ListItem,
  ListItemText,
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
import { useRef, useState } from "react";
import { Link as RouterLink } from "react-router";

import { ProblemAlert } from "@/shared/components/ProblemAlert";
import { useTeamChoices } from "@/shared/hooks/access";

import { useDocumentTypes, useIntakeBatch, useIntakeHistory, useUpload } from "./api";
import { DropZone } from "./components/DropZone";
import { OutcomeChip, StatusChip } from "./components/StatusChip";
import { formatBytes, formatDateTime, MAX_FILES, MAX_UPLOAD_BYTES, precheck } from "./format";
import type { IntakeBatchDetail } from "./types";

interface Picked {
  file: File;
  problem: string | null;
}

/** Upload Center: drop files, optionally say what they are, follow processing. */
export function UploadCenterPage() {
  const types = useDocumentTypes();
  const upload = useUpload();
  const [picked, setPicked] = useState<Picked[]>([]);
  const [docType, setDocType] = useState("");
  const { mine, choices } = useTeamChoices("documents.upload", "documents.manage");
  const [chosenTeam, setTeam] = useState<string | null>(null);
  const team = chosenTeam ?? (mine.length === 1 ? mine[0]!.id : "");
  const [comment, setComment] = useState("");
  const [progress, setProgress] = useState(0);
  const [batchId, setBatchId] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const batch = useIntakeBatch(batchId);

  const add = (files: File[]) => {
    setPicked((current) => {
      const known = new Set(current.map((p) => `${p.file.name}:${p.file.size}`));
      const fresh = files.filter((f) => !known.has(`${f.name}:${f.size}`)).map((file) => ({ file, problem: precheck(file) }));
      return [...current, ...fresh];
    });
  };

  const sendable = picked.filter((p) => p.problem === null);
  const tooMany = sendable.length > MAX_FILES;
  const tooLarge = sendable.reduce((total, p) => total + p.file.size, 0) > MAX_UPLOAD_BYTES;

  const start = () => {
    abort.current = new AbortController();
    setProgress(0);
    upload.mutate(
      {
        files: sendable.map((p) => p.file),
        docType,
        team,
        comment,
        onProgress: setProgress,
        signal: abort.current.signal,
      },
      {
        onSuccess: (result) => {
          setBatchId(result.id);
          setPicked([]);
          setComment("");
        },
      },
    );
  };

  return (
    <Stack spacing={2}>
      <Typography variant="h1">Upload Center</Typography>
      <Paper sx={{ p: 2 }}>
        <Stack spacing={2}>
          <DropZone onFiles={add} disabled={upload.isPending} />
          {picked.length > 0 && (
            <List dense aria-label="Files to upload" disablePadding>
              {picked.map((p, index) => (
                <ListItem
                  key={`${p.file.name}:${p.file.size}:${index}`}
                  secondaryAction={
                    <IconButton
                      edge="end"
                      aria-label={`Remove ${p.file.name}`}
                      disabled={upload.isPending}
                      onClick={() => setPicked((current) => current.filter((_, i) => i !== index))}
                    >
                      <DeleteOutline />
                    </IconButton>
                  }
                >
                  <ListItemText
                    primary={p.file.name}
                    secondary={p.problem ?? formatBytes(p.file.size)}
                    slotProps={{ secondary: { color: p.problem ? "error" : "text.secondary" } }}
                  />
                </ListItem>
              ))}
            </List>
          )}
          {tooMany && <Alert severity="warning">Upload at most {MAX_FILES} files at a time.</Alert>}
          {tooLarge && (
            <Alert severity="warning">
              Together the files are larger than {formatBytes(MAX_UPLOAD_BYTES)}. Upload them in smaller groups.
            </Alert>
          )}
          <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
            <TextField
              select
              label="Document type"
              value={docType}
              onChange={(event) => setDocType(event.target.value)}
              sx={{ minWidth: 240 }}
              helperText="Leave on Detect to let Fortunex recognise each file"
            >
              <MenuItem value="">Detect automatically</MenuItem>
              {(types.data ?? []).map((t) => (
                <MenuItem key={t.code} value={t.code}>
                  {t.name}
                </MenuItem>
              ))}
            </TextField>
            {choices.length > 0 && (
              <TextField
                select
                label="Team"
                value={choices.some((t) => t.id === team) ? team : ""}
                onChange={(event) => setTeam(event.target.value)}
                sx={{ minWidth: 200 }}
                helperText={team ? "This team will see the files" : "Found from the buyer, when one team serves it"}
              >
                <MenuItem value="">Not chosen</MenuItem>
                {choices.map((t) => (
                  <MenuItem key={t.id} value={t.id}>
                    {t.name}
                  </MenuItem>
                ))}
              </TextField>
            )}
            <TextField
              label="Comment"
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              slotProps={{ htmlInput: { maxLength: 500 } }}
              fullWidth
            />
          </Stack>
          {upload.isPending && (
            <Stack direction="row" spacing={2} alignItems="center">
              <Box sx={{ flexGrow: 1 }}>
                <LinearProgress variant="determinate" value={Math.round(progress * 100)} aria-label="Upload progress" />
              </Box>
              <Typography variant="body2">{Math.round(progress * 100)}%</Typography>
              <Button onClick={() => abort.current?.abort()}>Cancel</Button>
            </Stack>
          )}
          <ProblemAlert error={upload.error instanceof DOMException ? null : upload.error} />
          <Stack direction="row" justifyContent="flex-end">
            <Button
              variant="contained"
              disabled={sendable.length === 0 || tooMany || tooLarge || upload.isPending}
              onClick={start}
            >
              Upload {sendable.length > 0 ? `${sendable.length} file${sendable.length === 1 ? "" : "s"}` : ""}
            </Button>
          </Stack>
        </Stack>
      </Paper>
      {batch.data && <BatchResult batch={batch.data} />}
      <RecentIntake onOpen={setBatchId} />
    </Stack>
  );
}

function BatchResult({ batch }: { batch: IntakeBatchDetail }) {
  return (
    <Paper sx={{ p: 2 }}>
      <Typography variant="h2" gutterBottom>
        Received {formatDateTime(batch.received_at)}
      </Typography>
      <Typography variant="body2" color="text.secondary" gutterBottom>
        {batch.accepted_count} accepted · {batch.duplicate_count} already received · {batch.rejected_count} refused
      </Typography>
      <Table size="small" aria-label="Upload result">
        <TableHead>
          <TableRow>
            <TableCell>File</TableCell>
            <TableCell>Result</TableCell>
            <TableCell>Processing</TableCell>
            <TableCell>Details</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {batch.items.map((item) => {
            const target = item.version ?? item.duplicate_of;
            return (
              <TableRow key={item.id}>
                <TableCell sx={{ pl: item.parent_id ? 4 : undefined }}>
                  {target ? (
                    <Link component={RouterLink} to={`/documents/${target.document_id}`} underline="hover">
                      {item.original_name}
                    </Link>
                  ) : (
                    item.original_name
                  )}
                </TableCell>
                <TableCell>
                  <OutcomeChip outcome={item.outcome} />
                </TableCell>
                <TableCell>{item.version ? <StatusChip status={item.version.status} /> : "—"}</TableCell>
                <TableCell>{item.reason || item.version?.status_reason || ""}</TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </Paper>
  );
}

function RecentIntake({ onOpen }: { onOpen: (id: string) => void }) {
  const history = useIntakeHistory(1);
  return (
    <Paper sx={{ p: 2 }}>
      <Typography variant="h2" gutterBottom>
        My recent uploads
      </Typography>
      <ProblemAlert error={history.error} />
      {history.isLoading && <Skeleton variant="rounded" height={120} />}
      {history.data && history.data.results.length === 0 && (
        <Typography color="text.secondary">Nothing uploaded yet.</Typography>
      )}
      {history.data && history.data.results.length > 0 && (
        <Table size="small" aria-label="My recent uploads">
          <TableHead>
            <TableRow>
              <TableCell>Received</TableCell>
              <TableCell>Source</TableCell>
              <TableCell align="right">Files</TableCell>
              <TableCell align="right">Accepted</TableCell>
              <TableCell align="right">Already received</TableCell>
              <TableCell align="right">Refused</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {history.data.results.map((b) => (
              <TableRow key={b.id} hover onClick={() => onOpen(b.id)} sx={{ cursor: "pointer" }}>
                <TableCell>
                  <Link component="button" underline="hover" onClick={() => onOpen(b.id)}>
                    {formatDateTime(b.received_at)}
                  </Link>
                </TableCell>
                <TableCell>{b.source === "EMAIL" ? `E-mail from ${b.sender}` : "Upload"}</TableCell>
                <TableCell align="right">{b.file_count}</TableCell>
                <TableCell align="right">{b.accepted_count}</TableCell>
                <TableCell align="right">{b.duplicate_count}</TableCell>
                <TableCell align="right">{b.rejected_count}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </Paper>
  );
}
