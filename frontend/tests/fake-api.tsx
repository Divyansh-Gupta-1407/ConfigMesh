/** A stand-in for the backend. Its data has the generated types, so it matches the real API. */
import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";

import { createQueryClient } from "../src/api/queries";
import type {
  CurrentUser,
  Environment,
  Flag,
  FlagState,
  Organization,
  Permission,
} from "../src/api/types";
import { App } from "../src/app";

const NOW = "2026-12-30T10:00:00Z";
export const ORG = "/organizations/org-1";
export const PRODUCTION = `${ORG}/environments/production`;

export const organization: Organization = {
  id: "org-1",
  key: "acme",
  name: "Acme",
  created_at: NOW,
  updated_at: NOW,
};
const environment = (key: string, name: string, isProtected: boolean): Environment => ({
  id: key,
  organization_id: "org-1",
  key,
  name,
  protected: isProtected,
  created_at: NOW,
  updated_at: NOW,
});
export const flag: Flag = {
  id: "flag-1",
  organization_id: "org-1",
  key: "new_gateway",
  name: "New gateway",
  description: "",
  value_type: "boolean",
  default_value: false,
  sensitive: false,
  revision: 3,
  archived_at: null,
  created_at: NOW,
  updated_at: NOW,
};
export const state: FlagState = {
  flag_key: "new_gateway",
  value_type: "boolean",
  enabled: true,
  value: true,
  default_value: false,
  rollout_percentage: 20,
  rules: [],
  sensitive: false,
  revision: 7,
  updated_at: NOW,
};

export function user(permissions: Permission[], administrator = false): CurrentUser {
  return {
    user: {
      id: "user-1",
      email: "sam@example.com",
      display_name: "Sam",
      platform_administrator: administrator,
      disabled_at: null,
      created_at: NOW,
    },
    memberships: administrator ? [] : [{ organization, role: "viewer", permissions }],
  };
}

export const page = (...items: unknown[]) => ({ items, total: items.length });

export class Failure {
  readonly status: number;
  readonly detail: unknown;
  constructor(status: number, detail: unknown = "Refused") {
    this.status = status;
    this.detail = detail;
  }
}
type Answer = unknown;

export interface SentRequest {
  method: string;
  path: string;
  body: unknown;
  headers: Record<string, string>;
}

/** Open the dashboard at an address. `answers` maps "METHOD /path" to data or a function. */
export function open(path: string, permissions: Permission[], answers: Record<string, Answer>) {
  const sent: SentRequest[] = [];
  const all: Record<string, Answer> = {
    "GET /auth/me": user(permissions),
    "GET /organizations": page(organization),
    [`GET ${ORG}/environments`]: page(
      environment("production", "Production", true),
      environment("staging", "Staging", false),
    ),
    ...answers,
  };
  vi.stubGlobal("fetch", (url: string, init: RequestInit) => {
    const method = init.method ?? "GET";
    const address = url.replace(/^\/api\/v1/, "").replace(/\?.*$/, "");
    const body = typeof init.body === "string" ? (JSON.parse(init.body) as unknown) : null;
    sent.push({ method, path: address, body, headers: init.headers as Record<string, string> });
    const answer = all[`${method} ${address}`];
    const result =
      typeof answer === "function" ? (answer as (url: string) => unknown)(url) : answer;
    if (result instanceof Failure)
      return Promise.resolve(Response.json({ detail: result.detail }, { status: result.status }));
    if (result === undefined)
      return Promise.resolve(
        Response.json({ detail: `No answer for ${method} ${address}` }, { status: 404 }),
      );
    return Promise.resolve(
      result === null ? new Response(null, { status: 204 }) : Response.json(result),
    );
  });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return {
    /** Change an answer, as if something happened on the server. */
    answer: (request: string, value: Answer) => {
      all[request] = value;
    },
    changes: () => sent.filter(({ method }) => method !== "GET"),
  };
}
