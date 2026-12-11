import CloudUploadOutlined from "@mui/icons-material/CloudUploadOutlined";
import { Box, Button, Stack, Typography } from "@mui/material";
import { type DragEvent, type KeyboardEvent, useRef, useState } from "react";

import { ACCEPT } from "../format";

interface Props {
  onFiles: (files: File[]) => void;
  disabled?: boolean;
  multiple?: boolean;
  label?: string;
}

/** Drag-and-drop area that is also a keyboard- and screen-reader-friendly file button. */
export function DropZone({ onFiles, disabled = false, multiple = true, label = "Drop files here" }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);

  const take = (list: FileList | null) => {
    if (!list || disabled) return;
    const files = Array.from(list);
    if (files.length) onFiles(multiple ? files : files.slice(0, 1));
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setOver(false);
    take(event.dataTransfer.files);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      input.current?.click();
    }
  };

  return (
    <Box
      role="button"
      tabIndex={disabled ? -1 : 0}
      aria-disabled={disabled}
      aria-label={`${label}, or press Enter to choose files`}
      data-testid="drop-zone"
      onKeyDown={onKeyDown}
      onClick={() => !disabled && input.current?.click()}
      onDragOver={(event) => {
        event.preventDefault();
        if (!disabled) setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
      sx={{
        border: 2,
        borderStyle: "dashed",
        borderColor: over ? "primary.main" : "divider",
        bgcolor: over ? "action.hover" : "background.paper",
        borderRadius: 1,
        p: 4,
        textAlign: "center",
        cursor: disabled ? "default" : "pointer",
        opacity: disabled ? 0.6 : 1,
        outline: "none",
        "&:focus-visible": { borderColor: "primary.main" },
      }}
    >
      <Stack spacing={1} alignItems="center">
        <CloudUploadOutlined color="primary" sx={{ fontSize: 40 }} />
        <Typography fontWeight={600}>{label}</Typography>
        <Typography variant="body2" color="text.secondary">
          PDF, Excel, Word, CSV, RTF, ZIP, e-mails (.eml, .msg) and images · up to 100 MB each
        </Typography>
        <Button variant="outlined" size="small" tabIndex={-1} disabled={disabled}>
          Choose files
        </Button>
      </Stack>
      <input
        ref={input}
        type="file"
        hidden
        multiple={multiple}
        accept={ACCEPT}
        data-testid="file-input"
        onChange={(event) => {
          take(event.target.files);
          event.target.value = "";
        }}
      />
    </Box>
  );
}
