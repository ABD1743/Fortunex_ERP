import { CssBaseline, ThemeProvider, Typography } from "@mui/material";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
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
import { StandInPage } from "@/modules/approvals/StandInPage";
import { DocumentDetailPage } from "@/modules/documents/DocumentDetailPage";
import { DocumentsPage } from "@/modules/documents/DocumentsPage";
import { ProcessingQueuePage } from "@/modules/documents/ProcessingQueuePage";
import { UploadCenterPage } from "@/modules/documents/UploadCenterPage";
import { EmployeesPage } from "@/modules/hr/EmployeesPage";
import { CurrenciesPage } from "@/modules/masters/CurrenciesPage";
import { PARTY_KINDS } from "@/modules/masters/format";
import { PartyDetailPage } from "@/modules/masters/PartyDetailPage";
import { PartyListPage } from "@/modules/masters/PartyListPage";
import { SeasonsPage } from "@/modules/masters/SeasonsPage";
import { NotificationSettingsPage } from "@/modules/notifications/NotificationSettingsPage";
import { NotificationsPage } from "@/modules/notifications/NotificationsPage";
import { PasswordPage } from "@/modules/settings/PasswordPage";
import { HomePage } from "@/modules/home/HomePage";
import { ApiProvider } from "@/shared/api/ApiProvider";
import { CompanyProvider } from "@/shared/hooks/CompanyProvider";

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, refetchOnWindowFocus: false } },
});

const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { index: true, element: <HomePage /> },
      { path: "approvals", element: <ApprovalsPage /> },
      { path: "approvals/stand-in", element: <StandInPage /> },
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
      { path: "settings/password", element: <PasswordPage /> },
      { path: "administration/employees", element: <EmployeesPage /> },
      { path: "administration/companies", element: <CompaniesPage /> },
      { path: "administration/approval-policies", element: <ApprovalPoliciesPage /> },
      { path: "*", element: <Typography variant="h1">Page not found</Typography> },
    ],
  },
]);

/** ``signIn`` wraps the application with whoever signs people in (Microsoft Entra ID in production). */
export function App({ apiBaseUrl, signIn }: { apiBaseUrl: string; signIn: (app: ReactNode) => ReactNode }) {
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      {signIn(
        <QueryClientProvider client={queryClient}>
          <ApiProvider baseUrl={apiBaseUrl}>
            <CompanyProvider>
              <RouterProvider router={router} />
            </CompanyProvider>
          </ApiProvider>
        </QueryClientProvider>,
      )}
    </ThemeProvider>
  );
}
