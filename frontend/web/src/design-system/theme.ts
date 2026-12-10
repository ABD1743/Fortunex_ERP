import { createTheme } from "@mui/material/styles";

/**
 * Fortunex design tokens. Visual language follows Microsoft Dynamics 365 / Fluent:
 * dark navy app bar, neutral canvas, Segoe UI, compact density for data-heavy screens.
 */
export const tokens = {
  appBar: "#002050",
  appBarText: "#FFFFFF",
  brand: "#0F6CBD",
  brandHover: "#115EA3",
  canvas: "#FAF9F8",
  surface: "#FFFFFF",
  border: "#E1DFDD",
  textPrimary: "#201F1E",
  textSecondary: "#605E5C",
  navWidth: 240,
  navWidthCollapsed: 48,
  appBarHeight: 48,
} as const;

export const theme = createTheme({
  palette: {
    primary: { main: tokens.brand, dark: tokens.brandHover },
    background: { default: tokens.canvas, paper: tokens.surface },
    text: { primary: tokens.textPrimary, secondary: tokens.textSecondary },
    divider: tokens.border,
  },
  shape: { borderRadius: 4 },
  typography: {
    fontFamily: '"Segoe UI", "Segoe UI Web (West European)", -apple-system, BlinkMacSystemFont, Roboto, "Helvetica Neue", sans-serif',
    fontSize: 13,
    h1: { fontSize: "1.5rem", fontWeight: 600 },
    h2: { fontSize: "1.25rem", fontWeight: 600 },
    h3: { fontSize: "1.0625rem", fontWeight: 600 },
    button: { textTransform: "none", fontWeight: 600 },
  },
  components: {
    MuiButton: { defaultProps: { disableElevation: true, size: "small" } },
    MuiTextField: { defaultProps: { size: "small" } },
    MuiTableCell: { styleOverrides: { root: { paddingTop: 6, paddingBottom: 6 } } },
    MuiPaper: { defaultProps: { elevation: 0 }, styleOverrides: { root: { border: `1px solid ${tokens.border}` } } },
    MuiAppBar: { styleOverrides: { root: { border: "none" } } },
    MuiDrawer: { styleOverrides: { paper: { border: "none" } } },
  },
});
