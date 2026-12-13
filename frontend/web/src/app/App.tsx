import { InteractionType, type PublicClientApplication } from "@azure/msal-browser";
import { MsalAuthenticationTemplate, MsalProvider } from "@azure/msal-react";
import { CircularProgress, CssBaseline, Stack, ThemeProvider, Typography } from "@mui/material";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, RouterProvider } from "react-router";

import { theme } from "@/design-system/theme";
import { AppShell } from "@/layout/AppShell";
import { ApprovalPoliciesPage } from "@/modules/administration/ApprovalPoliciesPage";
import { CompaniesPage } from "@/modules/administration/CompaniesPage";
import { AutomationSettingsPage } from "@/modules/ai/AutomationSettingsPage";
import { DocumentInboxPage } from "@/modules/ai/DocumentInboxPage";
import { DraftReviewPage } from "@/modules/ai/DraftReviewPage";
import { ApprovalRequestPage } from "@/modules/approvals/ApprovalRequestPage";
import { ApprovalsPage } from "@/modules/approvals/ApprovalsPage";
import { DocumentDetailPage } from "@/modules/documents/DocumentDetailPage";
import { DocumentsPage } from "@/modules/documents/DocumentsPage";
import { ProcessingQueuePage } from "@/modules/documents/ProcessingQueuePage";
import { UploadCenterPage } from "@/modules/documents/UploadCenterPage";
import { CurrenciesPage } from "@/modules/masters/CurrenciesPage";
import { PARTY_KINDS } from "@/modules/masters/format";
import { PartyDetailPage } from "@/modules/masters/PartyDetailPage";
import { PartyListPage } from "@/modules/masters/PartyListPage";
import { SeasonsPage } from "@/modules/masters/SeasonsPage";
import { NotificationSettingsPage } from "@/modules/notifications/NotificationSettingsPage";
import { NotificationsPage } from "@/modules/notifications/NotificationsPage";
import { HomePage } from "@/modules/home/HomePage";
import { ApiProvider } from "@/shared/api/ApiProvider";
import { CompanyProvider } from "@/shared/hooks/CompanyProvider";

import type { AppConfig } from "./config";

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, refetchOnWindowFocus: false } },
});

const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { index: true, element: <HomePage /> },
      { path: "approvals", element: <ApprovalsPage /> },
      { path: "approvals/:requestId", element: <ApprovalRequestPage /> },
      { path: "ai/inbox", element: <DocumentInboxPage /> },
      { path: "ai/drafts/:draftId", element: <DraftReviewPage /> },
      { path: "ai/settings", element: <AutomationSettingsPage /> },
      { path: "documents", element: <DocumentsPage /> },
      { path: "documents/upload", element: <UploadCenterPage /> },
      { path: "documents/queue", element: <ProcessingQueuePage /> },
      { path: "documents/:documentId", element: <DocumentDetailPage /> },
      ...PARTY_KINDS.map((kind) => ({ path: kind.path.slice(1), element: <PartyListPage key={kind.role} kind={kind} /> })),
      { path: "masters/parties/:partyId", element: <PartyDetailPage /> },
      { path: "masters/seasons", element: <SeasonsPage /> },
      { path: "masters/currencies", element: <CurrenciesPage /> },
      { path: "notifications", element: <NotificationsPage /> },
      { path: "settings/notifications", element: <NotificationSettingsPage /> },
      { path: "administration/companies", element: <CompaniesPage /> },
      { path: "administration/approval-policies", element: <ApprovalPoliciesPage /> },
      { path: "*", element: <Typography variant="h1">Page not found</Typography> },
    ],
  },
]);

function Centered({ text }: { text: string }) {
  return (
    <Stack alignItems="center" justifyContent="center" spacing={2} sx={{ height: "100vh" }}>
      <CircularProgress size={28} />
      <Typography color="text.secondary">{text}</Typography>
    </Stack>
  );
}

export function App({ msal, config }: { msal: PublicClientApplication; config: AppConfig }) {
  return (
    <MsalProvider instance={msal}>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        <MsalAuthenticationTemplate
          interactionType={InteractionType.Redirect}
          authenticationRequest={{ scopes: [config.apiScope] }}
          loadingComponent={() => <Centered text="Signing you in…" />}
          errorComponent={({ error }) => <Centered text={`Sign-in failed: ${error?.errorMessage ?? "unknown error"}`} />}
        >
          <QueryClientProvider client={queryClient}>
            <ApiProvider config={config}>
              <CompanyProvider>
                <RouterProvider router={router} />
              </CompanyProvider>
            </ApiProvider>
          </QueryClientProvider>
        </MsalAuthenticationTemplate>
      </ThemeProvider>
    </MsalProvider>
  );
}
