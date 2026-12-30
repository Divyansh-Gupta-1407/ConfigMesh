import { useOutletContext, useParams } from "react-router";

import type { Environment, Organization, Permission } from "../api/types";

/** What every page of an organization knows. */
export interface OrganizationContext {
  organization: Organization;
  environments: Environment[];
  /**
   * Whether the user has a permission. This only decides what the page offers; the backend
   * checks every request itself.
   */
  may: (permission: Permission) => boolean;
}

export const useOrganization = () => useOutletContext<OrganizationContext>();

/** The environment in the address. The layout shows a message instead if it does not exist. */
export function useEnvironment() {
  const context = useOrganization();
  const { environmentKey } = useParams();
  const environment = context.environments.find(({ key }) => key === environmentKey);
  if (!environment) throw new Error("This page needs an environment");
  return {
    ...context,
    environment,
    /** Whether the user may change flags here. */
    mayChange: context.may(environment.protected ? "release" : "edit"),
    /** Whether the user may change what a flag has in common in all environments. */
    mayChangeAll: context.may(
      context.environments.some((other) => other.protected) ? "release" : "edit",
    ),
  };
}
