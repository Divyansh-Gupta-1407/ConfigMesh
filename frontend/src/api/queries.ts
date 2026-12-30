/** Everything the dashboard asks the API, as React hooks. */
import {
  MutationCache,
  QueryCache,
  QueryClient,
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { ApiError, request } from "./client";
import type {
  AuditEntry,
  ConnectionList,
  CurrentUser,
  Environment,
  EnvironmentCreate,
  EnvironmentUpdate,
  Flag,
  FlagCreate,
  FlagState,
  FlagStateUpdate,
  FlagUpdate,
  LoginRequest,
  Organization,
  OrganizationCreate,
  Page,
  PasswordSetup,
  RollbackRequest,
  RollbackResult,
  Version,
  VersionSummary,
} from "./types";

const ME = ["me"];

export function createQueryClient(): QueryClient {
  // A session can end at any time. Without a user, the pages lead to the login.
  const onError = (error: Error) => {
    if (error instanceof ApiError && error.status === 401) client.setQueryData(ME, null);
  };
  const client = new QueryClient({
    queryCache: new QueryCache({ onError }),
    mutationCache: new MutationCache({ onError }),
    defaultOptions: {
      queries: {
        refetchOnWindowFocus: false,
        // Asking again helps only if the server had a problem, not if it refused.
        retry: (failures, error) =>
          failures < 2 && error instanceof ApiError && (error.status === 0 || error.status >= 500),
      },
    },
  });
  return client;
}

const organizationPath = (id: string) => `/organizations/${encodeURIComponent(id)}`;
const environmentPath = (id: string, key: string) =>
  `${organizationPath(id)}/environments/${encodeURIComponent(key)}`;

/** Lists come in pages of at most 100. */
async function getAll<Item>(path: string): Promise<Item[]> {
  const items: Item[] = [];
  for (;;) {
    const page = await request<Page<Item>>("GET", `${path}?limit=100&offset=${items.length}`);
    items.push(...page.items);
    if (page.items.length === 0 || items.length >= page.total) return items;
  }
}

/** Changes can affect several pages (a flag, its history, the audit log), so reload them all. */
function useChange<Input, Result>(change: (input: Input) => Promise<Result>) {
  const client = useQueryClient();
  return useMutation({ mutationFn: change, onSuccess: () => client.invalidateQueries() });
}

// Login

export function useCurrentUser() {
  return useQuery({
    queryKey: ME,
    staleTime: Infinity,
    queryFn: async () => {
      try {
        return await request<CurrentUser>("GET", "/auth/me");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
  });
}

/** Nothing that one user loaded may be shown to the next. */
function forgetData(client: QueryClient) {
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== ME[0] });
}

export function useLogin() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (data: Omit<LoginRequest, "cookie">) =>
      request("POST", "/auth/login", { ...data, cookie: true } satisfies LoginRequest),
    onSuccess: async () => {
      forgetData(client);
      await client.invalidateQueries({ queryKey: ME });
    },
  });
}

export function useLogout() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => request("POST", "/auth/logout"),
    onSuccess: () => {
      client.setQueryData(ME, null);
      forgetData(client);
    },
  });
}

export function useSetUpPassword() {
  return useMutation({
    mutationFn: (data: PasswordSetup) => request("POST", "/auth/password-setup", data),
  });
}

// Organizations and environments

export function useOrganizations() {
  return useQuery({
    queryKey: ["organizations"],
    queryFn: () => getAll<Organization>("/organizations"),
  });
}

export function useCreateOrganization() {
  return useChange((data: OrganizationCreate) =>
    request<Organization>("POST", "/organizations", data),
  );
}

export function useEnvironments(organizationId: string) {
  return useQuery({
    queryKey: ["environments", organizationId],
    queryFn: () => getAll<Environment>(`${organizationPath(organizationId)}/environments`),
  });
}

export function useCreateEnvironment(organizationId: string) {
  return useChange((data: EnvironmentCreate) =>
    request<Environment>("POST", `${organizationPath(organizationId)}/environments`, data),
  );
}

export function useUpdateEnvironment(organizationId: string, key: string) {
  return useChange((data: EnvironmentUpdate) =>
    request<Environment>("PATCH", environmentPath(organizationId, key), data),
  );
}

// Flags

export interface FlagWithState {
  flag: Flag;
  state: FlagState;
}

export function useFlags(organizationId: string, environmentKey: string) {
  return useQuery({
    queryKey: ["flags", organizationId, environmentKey],
    queryFn: async (): Promise<FlagWithState[]> => {
      const [flags, states] = await Promise.all([
        getAll<Flag>(`${organizationPath(organizationId)}/flags`),
        getAll<FlagState>(`${environmentPath(organizationId, environmentKey)}/flags`),
      ]);
      const byKey = new Map(states.map((state) => [state.flag_key, state]));
      return flags.flatMap((flag) => {
        const state = byKey.get(flag.key);
        return state ? [{ flag, state }] : [];
      });
    },
  });
}

export function useFlag(organizationId: string, environmentKey: string, flagKey: string) {
  const key = encodeURIComponent(flagKey);
  return useQuery({
    queryKey: ["flag", organizationId, environmentKey, flagKey],
    // Forms start from this data, so they must not start from an old copy.
    gcTime: 0,
    // Loading a newer revision replaces a form, so do that only when asked to.
    refetchOnReconnect: false,
    queryFn: async (): Promise<FlagWithState> => {
      const [flag, state] = await Promise.all([
        request<Flag>("GET", `${organizationPath(organizationId)}/flags/${key}`),
        request<FlagState>(
          "GET",
          `${environmentPath(organizationId, environmentKey)}/flags/${key}`,
        ),
      ]);
      return { flag, state };
    },
  });
}

export function useCreateFlag(organizationId: string) {
  return useChange((data: FlagCreate) =>
    request<Flag>("POST", `${organizationPath(organizationId)}/flags`, data),
  );
}

export function useUpdateFlag(organizationId: string, flagKey: string) {
  return useChange((data: FlagUpdate) =>
    request<Flag>("PATCH", `${organizationPath(organizationId)}/flags/${flagKey}`, data),
  );
}

export function useArchiveFlag(organizationId: string, flagKey: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => request("DELETE", `${organizationPath(organizationId)}/flags/${flagKey}`),
    // The flag's own page is still open for a moment; reloading it would show an error.
    onSuccess: () =>
      client.invalidateQueries({ predicate: (query) => query.queryKey[0] !== "flag" }),
  });
}

export function useUpdateFlagState(
  organizationId: string,
  environmentKey: string,
  flagKey: string,
) {
  return useChange((data: FlagStateUpdate) =>
    request<FlagState>(
      "PATCH",
      `${environmentPath(organizationId, environmentKey)}/flags/${flagKey}`,
      data,
    ),
  );
}

// History

export function useVersions(
  organizationId: string,
  environmentKey: string,
  limit: number,
  offset: number,
) {
  return useQuery({
    queryKey: ["versions", organizationId, environmentKey, limit, offset],
    placeholderData: keepPreviousData,
    queryFn: () =>
      request<Page<VersionSummary>>(
        "GET",
        `${environmentPath(organizationId, environmentKey)}/versions?limit=${limit}&offset=${offset}`,
      ),
  });
}

/** Load a version with the one before it, and the current one. */
export function useVersionComparison(
  organizationId: string,
  environmentKey: string,
  version: number,
) {
  const path = environmentPath(organizationId, environmentKey);
  return useQuery({
    queryKey: ["version", organizationId, environmentKey, version],
    queryFn: async () => {
      const [selected, previous, current] = await Promise.all([
        request<Version>("GET", `${path}/versions/${version}`),
        version > 1 ? request<Version>("GET", `${path}/versions/${version - 1}`) : null,
        request<Version>("GET", `${path}/configuration`),
      ]);
      return { selected, previous, current };
    },
  });
}

export function useRollback(organizationId: string, environmentKey: string) {
  return useChange((data: RollbackRequest) =>
    request<RollbackResult>(
      "POST",
      `${environmentPath(organizationId, environmentKey)}/rollback`,
      data,
    ),
  );
}

// Audit log and SDK connections

export function useAuditLog(organizationId: string, limit: number, offset: number) {
  return useQuery({
    queryKey: ["audit-log", organizationId, limit, offset],
    placeholderData: keepPreviousData,
    queryFn: () =>
      request<Page<AuditEntry>>(
        "GET",
        `${organizationPath(organizationId)}/audit-log?limit=${limit}&offset=${offset}`,
      ),
  });
}

export function useConnections(organizationId: string, environmentKey: string) {
  return useQuery({
    queryKey: ["connections", organizationId, environmentKey],
    refetchInterval: 5000,
    queryFn: () =>
      request<ConnectionList>(
        "GET",
        `${environmentPath(organizationId, environmentKey)}/sdk-connections`,
      ),
  });
}
