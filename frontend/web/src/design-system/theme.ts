import { createTheme } from "@mui/material/styles";

/**
 * Fortunex design tokens. Layout and density follow Microsoft Dynamics 365 / Fluent; the colours are
 * those of the Fortunex logo: yellow (#FCDF59) and charcoal (#333132).
 *
 * Yellow has too little contrast on white for text, icons or thin lines that carry meaning. It is a
 * surface with charcoal on it (buttons, avatar, active marks); `link` is its readable dark tone.
 */
export const tokens = {
  yellow: "#FCDF59",
  yellowHover: "#F5D131",
  yellowEdge: "#D9B81E",
  yellowTint: "#FEF7D8",
  charcoal: "#333132",
  charcoalDark: "#1F1E1E",
  link: "#725A00",
  appBar: "#333132",
  appBarText: "#FFFFFF",
  navSurface: "#FFFFFF",
  canvas: "#F7F6F4",
  surface: "#FFFFFF",
  border: "#E3E1DE",
  tableHead: "#FAF9F7",
  textPrimary: "#242323",
  textSecondary: "#605E5C",
  navWidth: 240,
  navWidthCollapsed: 48,
  appBarHeight: 52,
} as const;

const focusRing = { outline: `2px solid ${tokens.link}`, outlineOffset: 1 };

export const theme = createTheme({
  palette: {
    primary: { main: tokens.charcoal, dark: tokens.charcoalDark, contrastText: "#FFFFFF" },
    secondary: { main: tokens.yellow, dark: tokens.yellowHover, contrastText: tokens.charcoal },
    background: { default: tokens.canvas, paper: tokens.surface },
    text: { primary: tokens.textPrimary, secondary: tokens.textSecondary },
    divider: tokens.border,
  },
  shape: { borderRadius: 6 },
  typography: {
    fontFamily: '"Segoe UI", "Segoe UI Web (West European)", -apple-system, BlinkMacSystemFont, Roboto, "Helvetica Neue", sans-serif',
    fontSize: 13,
    h1: { fontSize: "1.5rem", fontWeight: 600 },
    h2: { fontSize: "1.25rem", fontWeight: 600 },
    h3: { fontSize: "1.0625rem", fontWeight: 600 },
    button: { textTransform: "none", fontWeight: 600 },
  },
  components: {
    MuiButton: {
      defaultProps: { disableElevation: true, size: "small" },
      styleOverrides: {
        root: {
          "&.Mui-focusVisible": focusRing,
          // The main action of a screen carries the brand colour.
          "&.MuiButton-containedPrimary:not(.Mui-disabled)": {
            backgroundColor: tokens.yellow,
            color: tokens.charcoal,
            boxShadow: `inset 0 0 0 1px ${tokens.yellowEdge}`,
            "&:hover": { backgroundColor: tokens.yellowHover },
          },
        },
      },
    },
    MuiIconButton: { styleOverrides: { root: { "&.Mui-focusVisible": focusRing } } },
    MuiLink: { styleOverrides: { root: { color: tokens.link } } },
    MuiTabs: { styleOverrides: { indicator: { height: 3, backgroundColor: tokens.yellowEdge } } },
    MuiTextField: { defaultProps: { size: "small" } },
    MuiTableCell: {
      styleOverrides: {
        root: { paddingTop: 7, paddingBottom: 7 },
        head: { backgroundColor: tokens.tableHead, color: tokens.textSecondary, fontWeight: 600, whiteSpace: "nowrap" },
      },
    },
    MuiPaper: { defaultProps: { elevation: 0 }, styleOverrides: { root: { border: `1px solid ${tokens.border}` } } },
    MuiAppBar: { styleOverrides: { root: { border: "none", borderRadius: 0 } } },
    MuiDrawer: { styleOverrides: { paper: { borderRadius: 0 } } },
  },
});
