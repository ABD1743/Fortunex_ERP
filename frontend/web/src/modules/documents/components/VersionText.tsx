import { Box, Skeleton, Table, TableBody, TableCell, TableRow, Typography } from "@mui/material";

import { ProblemAlert } from "@/shared/components/ProblemAlert";

import { useVersionText } from "../api";

/** The text intake read from a document version: pages of text, or the sheets' cells. */
export function VersionText({
  versionId,
  maxHeight,
  maxRows = 50,
}: {
  versionId: string;
  maxHeight: number | string;
  maxRows?: number;
}) {
  const text = useVersionText(versionId);
  return (
    <>
      <ProblemAlert error={text.error} />
      {text.isLoading && <Skeleton variant="rounded" height={200} />}
      {text.data && (
        <Box sx={{ maxHeight, overflow: "auto" }}>
          {text.data.pages.map((page) => (
            <Box key={page.no} sx={{ mb: 2 }}>
              <Typography variant="caption" color="text.secondary">
                Page {page.no}
                {page.method === "OCR" ? " · OCR" : ""}
              </Typography>
              <Typography component="pre" variant="body2" sx={{ whiteSpace: "pre-wrap", fontFamily: "inherit", m: 0 }}>
                {page.text}
              </Typography>
            </Box>
          ))}
          {text.data.sheets.map((sheet) => (
            <Box key={sheet.name} sx={{ mb: 2 }}>
              <Typography variant="caption" color="text.secondary">
                Sheet {sheet.name} · {sheet.row_count} rows
              </Typography>
              <Table size="small" aria-label={`Sheet ${sheet.name}`}>
                <TableBody>
                  {sheet.rows.slice(0, maxRows).map((row, r) => (
                    <TableRow key={r}>
                      {row.map((cell, c) => (
                        <TableCell key={c}>{cell}</TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Box>
          ))}
          {text.data.truncated && (
            <Typography variant="body2" color="text.secondary">
              Only the beginning is shown. Download the file to see all of it.
            </Typography>
          )}
        </Box>
      )}
    </>
  );
}
