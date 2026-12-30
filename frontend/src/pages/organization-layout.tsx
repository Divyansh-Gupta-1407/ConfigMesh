import { useState, type ReactNode } from "react";
import { NavLink, Navigate, Outlet, useLocation, useNavigate, useParams } from "react-router";

import { useCurrentUser, useEnvironments, useOrganizations } from "../api/queries";
import type { Environment, Organization } from "../api/types";
import { Badge, Empty, Loaded, inputStyle } from "../components/ui";
import { useOrganization, type OrganizationContext } from "./access";

function Tab({ to, end, children }: { to: string; end?: boolean; children: ReactNode }) {
  return (
    <NavLink
      to={to}
      end={end ?? false}
      className={({ isActive }) =>
        `border-b-2 px-1 py-2 text-sm font-medium ${
          isActive
            ? "border-indigo-700 text-indigo-800"
            : "border-transparent text-slate-600 hover:text-slate-900"
        }`
      }
    >
      {children}
    </NavLink>
  );
}

function Layout({
  organization,
  organizations,
  environments,
}: {
  organization: Organization;
  organizations: Organization[];
  environments: Environment[];
}) {
  const navigate = useNavigate();
  const { data: me } = useCurrentUser();
  const { environmentKey } = useParams();
  const { pathname } = useLocation();
  // Pages about the whole organization keep the environment that was open before.
  const [lastKey, setLastKey] = useState(environmentKey);
  if (environmentKey && environmentKey !== lastKey) setLastKey(environmentKey);

  const environment =
    environments.find(({ key }) => key === (environmentKey ?? lastKey)) ??
    (environmentKey ? undefined : environments[0]);
  const permissions =
    me?.memberships.find((membership) => membership.organization.id === organization.id)
      ?.permissions ?? [];
  const context: OrganizationContext = {
    organization,
    environments,
    may: (permission) =>
      (me?.user.platform_administrator ?? false) || permissions.includes(permission),
  };
  const base = `/organizations/${organization.id}`;
  const environmentBase = environment && `${base}/environments/${environment.key}`;

  return (
    <>
      <div className="flex flex-wrap items-end gap-4">
        <label className="text-xs font-medium text-slate-600">
          Organization
          <select
            aria-label="Organization"
            className={`${inputStyle} mt-1`}
            value={organization.id}
            onChange={(event) => void navigate(`/organizations/${event.target.value}`)}
          >
            {organizations.map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </label>
        {environments.length > 0 && (
          <label className="text-xs font-medium text-slate-600">
            Environment
            <select
              aria-label="Environment"
              className={`${inputStyle} mt-1`}
              value={environment?.key ?? ""}
              onChange={(event) => {
                // Stay in the same section, for example the history.
                const section = /\/environments\/[^/]+\/(history|connections)/.exec(pathname);
                void navigate(
                  `${base}/environments/${event.target.value}/${section?.[1] ?? "flags"}`,
                );
              }}
            >
              {!environment && <option value="">Choose…</option>}
              {environments.map(({ key, name }) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        )}
        {environment?.protected && <Badge color="amber">Protected</Badge>}
      </div>
      <nav
        aria-label="Sections"
        className="mt-4 mb-6 flex flex-wrap gap-5 border-b border-slate-200"
      >
        {environmentBase && (
          <>
            <Tab to={`${environmentBase}/flags`}>Flags</Tab>
            <Tab to={`${environmentBase}/history`}>History</Tab>
            <Tab to={`${environmentBase}/connections`}>SDK connections</Tab>
          </>
        )}
        <Tab to={`${base}/environments`} end>
          Environments
        </Tab>
        {context.may("administer") && <Tab to={`${base}/audit-log`}>Audit log</Tab>}
      </nav>
      {environmentKey && !environment ? (
        <Empty title="This environment does not exist." />
      ) : (
        // The key gives each environment fresh pages, without input meant for another one.
        <Outlet key={environmentKey} context={context} />
      )}
    </>
  );
}

export function OrganizationLayout() {
  const { organizationId = "" } = useParams();
  const organizations = useOrganizations();
  const environments = useEnvironments(organizationId);
  return (
    <Loaded query={organizations}>
      {(all) => {
        const organization = all.find(({ id }) => id === organizationId);
        if (!organization)
          return (
            <Empty title="Organization not found">
              It does not exist, or you are not a member of it.
            </Empty>
          );
        return (
          <Loaded query={environments}>
            {(items) => (
              <Layout
                key={organizationId}
                organization={organization}
                organizations={all}
                environments={items}
              />
            )}
          </Loaded>
        );
      }}
    </Loaded>
  );
}

/** Open the first environment, or the page on which to create one. */
export function OrganizationHome() {
  const { environments } = useOrganization();
  const first = environments[0];
  return <Navigate to={first ? `environments/${first.key}/flags` : "environments"} replace />;
}
