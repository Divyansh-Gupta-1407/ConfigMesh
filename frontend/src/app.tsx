import { Navigate, Outlet, Route, Routes, useLocation } from "react-router";

import { useCurrentUser } from "./api/queries";
import { Empty, Loaded, PageTitle } from "./components/ui";
import { AccountBar } from "./pages/account-bar";
import { AuditLogPage } from "./pages/audit-log";
import { ConnectionsPage } from "./pages/connections";
import { EnvironmentsPage } from "./pages/environments";
import { FlagPage } from "./pages/flag";
import { FlagsPage } from "./pages/flags";
import { HistoryPage } from "./pages/history";
import { LoginPage } from "./pages/login";
import { NewFlagPage } from "./pages/new-flag";
import { OrganizationHome, OrganizationLayout } from "./pages/organization-layout";
import { OrganizationsPage } from "./pages/organizations";
import { PasswordSetupPage } from "./pages/password-setup";
import { VersionPage } from "./pages/version";

function RequireLogin() {
  const location = useLocation();
  return (
    <Loaded query={useCurrentUser()}>
      {(me) =>
        me ? <Outlet /> : <Navigate to="/login" replace state={{ from: location.pathname }} />
      }
    </Loaded>
  );
}

function NotFoundPage() {
  return (
    <>
      <PageTitle title="Page not found" />
      <Empty title="There is nothing at this address." />
    </>
  );
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/password-setup" element={<PasswordSetupPage />} />
      <Route element={<RequireLogin />}>
        <Route element={<AccountBar />}>
          <Route index element={<OrganizationsPage />} />
          <Route path="organizations/:organizationId" element={<OrganizationLayout />}>
            <Route index element={<OrganizationHome />} />
            <Route path="environments" element={<EnvironmentsPage />} />
            <Route path="audit-log" element={<AuditLogPage />} />
            <Route path="environments/:environmentKey">
              <Route index element={<Navigate to="flags" replace />} />
              <Route path="flags" element={<FlagsPage />} />
              <Route path="flags/:flagKey" element={<FlagPage />} />
              <Route path="new-flag" element={<NewFlagPage />} />
              <Route path="history" element={<HistoryPage />} />
              <Route path="history/:version" element={<VersionPage />} />
              <Route path="connections" element={<ConnectionsPage />} />
            </Route>
            <Route path="*" element={<NotFoundPage />} />
          </Route>
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
    </Routes>
  );
}
