import { screen, waitFor, within } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";

import { Failure, ORG, PRODUCTION, flag, open, page, state, user } from "./fake-api";

const FLAG = `${PRODUCTION}/flags/new_gateway`;
const flagAnswers = { [`GET ${ORG}/flags/new_gateway`]: flag, [`GET ${FLAG}`]: state };
const button = (name: string | RegExp) => screen.findByRole("button", { name });

describe("login", () => {
  test("leads to the page that was asked for", async () => {
    const api = open(`${PRODUCTION}/flags`, [], {
      "GET /auth/me": new Failure(401),
      [`GET ${ORG}/flags`]: page(flag),
      [`GET ${PRODUCTION}/flags`]: page(state),
    });
    api.answer("POST /auth/login", () => {
      api.answer("GET /auth/me", user(["view"]));
      return { token: null, expires_at: "" };
    });
    await userEvent.type(await screen.findByLabelText("Email"), "sam@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "secret");
    await userEvent.click(await button("Log in"));

    expect(await screen.findByRole("link", { name: "New gateway" })).toBeVisible();
    expect(api.changes()[0]).toMatchObject({
      body: { email: "sam@example.com", password: "secret", cookie: true },
      headers: { "X-ConfigMesh-Dashboard": "1" },
    });
  });

  test("shows why it failed", async () => {
    open("/login", [], {
      "GET /auth/me": new Failure(401),
      "POST /auth/login": new Failure(401, "Wrong email or password"),
    });
    await userEvent.type(await screen.findByLabelText("Email"), "sam@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(await button("Log in"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong email or password");
  });

  test("is asked for again when the session has ended", async () => {
    open(`${PRODUCTION}/history`, ["view"], { [`GET ${PRODUCTION}/versions`]: new Failure(401) });
    expect(await screen.findByLabelText("Password")).toBeVisible();
  });

  test("a failed logout is not hidden", async () => {
    open("/", ["view"], { "POST /auth/logout": new Failure(503, "Database unavailable") });
    await userEvent.click(await button("Log out"));
    expect(await screen.findByText("You are still logged in.")).toBeVisible();
  });

  test("password setup checks the input first", async () => {
    const api = open("/password-setup", [], { "POST /auth/password-setup": null });
    await userEvent.type(screen.getByLabelText("One-time token"), "cmu_x");
    await userEvent.type(screen.getByLabelText("New password"), "long enough password");
    await userEvent.type(screen.getByLabelText("Repeat the password"), "different");
    await userEvent.click(await button("Set password"));
    expect(screen.getByText("The passwords are not the same.")).toBeVisible();
    expect(api.changes()).toEqual([]);

    await userEvent.clear(screen.getByLabelText("Repeat the password"));
    await userEvent.type(screen.getByLabelText("Repeat the password"), "long enough password");
    await userEvent.click(await button("Set password"));
    expect(await screen.findByText(/Your password is set/)).toBeVisible();
  });
});

describe("flags", () => {
  test("are listed and can be searched", async () => {
    const other = { ...flag, id: "flag-2", key: "timeout", name: "Timeout" };
    open(`${PRODUCTION}/flags`, ["view"], {
      [`GET ${ORG}/flags`]: page(flag, other),
      [`GET ${PRODUCTION}/flags`]: page(state, { ...state, flag_key: "timeout", enabled: false }),
    });
    const row = (await screen.findByRole("link", { name: "New gateway" })).closest("tr");
    expect(row).toHaveTextContent("On20% of users");
    expect(screen.queryByRole("link", { name: "New flag" })).toBeNull();
    await userEvent.type(screen.getByLabelText("Search flags"), "TIME");
    expect(screen.queryByRole("link", { name: "New gateway" })).toBeNull();
    expect(screen.getByRole("link", { name: "Timeout" })).toBeVisible();
  });

  test("more than one page is loaded", async () => {
    const flags = Array.from({ length: 101 }, (_, i) => ({
      ...flag,
      id: `${i}`,
      key: `f${i}`,
      name: `F${i}`,
    }));
    const states = flags.map(({ key }) => ({ ...state, flag_key: key }));
    const slice = (items: unknown[]) => (url: string) => {
      const offset = Number(new URL(url, "http://x").searchParams.get("offset"));
      return { items: items.slice(offset, offset + 100), total: items.length };
    };
    open(`${PRODUCTION}/flags`, ["view"], {
      [`GET ${ORG}/flags`]: slice(flags),
      [`GET ${PRODUCTION}/flags`]: slice(states),
    });
    expect(await screen.findByRole("link", { name: "F100" })).toBeVisible();
  });

  test("an empty list and an error look different", async () => {
    const api = open(`${PRODUCTION}/flags`, ["view", "edit"], {
      [`GET ${ORG}/flags`]: new Failure(403, "No access"),
      [`GET ${PRODUCTION}/flags`]: page(),
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("No access");
    expect(screen.queryByText("No feature flags yet")).toBeNull();
    api.answer(`GET ${ORG}/flags`, page());
    await userEvent.click(await button("Try again"));
    expect(await screen.findByText("No feature flags yet")).toBeVisible();
  });

  test("a new flag is checked and then created", async () => {
    const api = open(`${PRODUCTION}/new-flag`, ["view", "edit"], {
      ...flagAnswers,
      [`POST ${ORG}/flags`]: flag,
    });
    await userEvent.type(await screen.findByLabelText("Name"), "New gateway");
    await userEvent.type(screen.getByLabelText("Key"), "New Gateway");
    await userEvent.selectOptions(screen.getByLabelText("Type"), "number");
    await userEvent.click(await button("Create flag"));
    expect(screen.getByLabelText("Key")).toBeInvalid();
    expect(screen.getByLabelText("Value when off")).toBeInvalid();
    expect(api.changes()).toEqual([]);

    await userEvent.clear(screen.getByLabelText("Key"));
    await userEvent.type(screen.getByLabelText("Key"), "new_gateway");
    await userEvent.type(screen.getByLabelText("Value when off"), "30");
    await userEvent.click(await button("Create flag"));
    expect(await screen.findByRole("heading", { name: "New gateway" })).toBeVisible();
    expect(api.changes()[0]?.body).toEqual({
      key: "new_gateway",
      name: "New gateway",
      description: "",
      value_type: "number",
      sensitive: false,
      default_value: 30,
    });
  });
});

describe("editing a flag", () => {
  const release = ["view", "edit", "release"] as const;

  test("sends only what changed, with the revision", async () => {
    const api = open(FLAG, [...release], flagAnswers);
    api.answer(`PATCH ${FLAG}`, () => {
      const next = { ...state, rollout_percentage: 50, revision: 8 };
      api.answer(`GET ${FLAG}`, next);
      return next;
    });
    const percentage = await screen.findByLabelText("Rollout percentage");
    expect(await button("Save changes in Production")).toBeDisabled();
    await userEvent.clear(percentage);
    await userEvent.type(percentage, "150");
    await userEvent.click(await button("Save changes in Production"));
    expect(percentage).toBeInvalid();
    expect(api.changes()).toEqual([]);

    await userEvent.clear(percentage);
    await userEvent.type(percentage, "50");
    await userEvent.click(await button("Save changes in Production"));
    expect(await screen.findByText(/^Saved\./)).toBeVisible();
    expect(screen.getByLabelText("Rollout percentage")).toHaveValue("50");
    expect(api.changes().map(({ body }) => body)).toEqual([
      { expected_revision: 7, rollout_percentage: 50 },
    ]);
  });

  test("adds a targeting rule", async () => {
    const api = open(FLAG, [...release], { ...flagAnswers, [`PATCH ${FLAG}`]: state });
    await userEvent.click(await button("Add rule"));
    const rule = within(screen.getByRole("listitem", { name: "Rule 1" }));
    await userEvent.click(rule.getByRole("button", { name: "Add condition" }));
    const [country, age] = rule.getAllByLabelText("Attribute");
    const [isIn, atLeast] = rule.getAllByLabelText("Comparison");
    if (!country || !age || !isIn || !atLeast) throw new Error("two conditions expected");
    await userEvent.type(country, "country");
    await userEvent.selectOptions(isIn, "in");
    await userEvent.type(age, "age");
    await userEvent.selectOptions(atLeast, "greater_than_or_equal");
    const values = () => rule.getAllByLabelText("Value");
    await userEvent.type(values()[0] as HTMLElement, "IN{enter}US");
    await userEvent.type(values()[1] as HTMLElement, "x");
    await userEvent.click(await button("Save changes in Production"));
    expect(rule.getByText("Enter a number.")).toBeVisible();
    expect(api.changes()).toEqual([]);

    await userEvent.clear(values()[1] as HTMLElement);
    await userEvent.type(values()[1] as HTMLElement, "18");
    await userEvent.click(await button("Save changes in Production"));
    await waitFor(() => expect(api.changes()).toHaveLength(1));
    expect(api.changes()[0]?.body).toEqual({
      expected_revision: 7,
      rules: [
        {
          key: "rule-1",
          rollout_percentage: 100,
          condition: {
            all: [
              { attribute: "country", operator: "in", value: ["IN", "US"] },
              { attribute: "age", operator: "greater_than_or_equal", value: 18 },
            ],
          },
        },
      ],
    });
  });

  test("never overwrites someone else's change", async () => {
    const api = open(FLAG, [...release], {
      ...flagAnswers,
      [`PATCH ${FLAG}`]: new Failure(409, "Changed"),
    });
    await userEvent.click(await screen.findByRole("switch"));
    await userEvent.click(await button("Save changes in Production"));
    expect(await screen.findByText(/Someone else changed this flag/)).toBeVisible();
    expect(screen.getByRole("switch")).not.toBeChecked();

    api.answer(`GET ${FLAG}`, { ...state, rollout_percentage: 80, revision: 8 });
    await userEvent.click(await button(/load the latest/));
    await waitFor(() => expect(screen.getByLabelText("Rollout percentage")).toHaveValue("80"));
    expect(screen.queryByText(/Someone else changed/)).toBeNull();
  });

  test("a sensitive value is never shown, and kept if left empty", async () => {
    const secret = { value_type: "string", sensitive: true } as const;
    const api = open(FLAG, [...release], {
      [`GET ${ORG}/flags/new_gateway`]: { ...flag, ...secret, default_value: null },
      [`GET ${FLAG}`]: { ...state, ...secret, value: null, default_value: null },
      [`PATCH ${FLAG}`]: state,
    });
    expect(await screen.findByLabelText("Value when on")).toHaveValue("");
    await userEvent.click(screen.getByRole("switch"));
    await userEvent.click(await button("Save changes in Production"));
    await waitFor(() => expect(api.changes()).toHaveLength(1));
    expect(api.changes()[0]?.body).toEqual({ expected_revision: 7, enabled: false });
  });

  test("a protected environment is read-only without the release permission", async () => {
    open(FLAG, ["view", "edit"], flagAnswers);
    expect(await screen.findByRole("switch")).toBeDisabled();
    expect(screen.queryByRole("button", { name: /Save changes/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Archive flag" })).toBeNull();
    expect(screen.getByRole("button", { name: "Save for all environments" })).toBeVisible();
  });

  test("an unprotected environment needs only the edit permission", async () => {
    const staging = FLAG.replace("production", "staging");
    open(staging, ["view", "edit"], { ...flagAnswers, [`GET ${staging}`]: state });
    expect(await screen.findByRole("switch")).toBeEnabled();
  });

  test("archiving asks first", async () => {
    const api = open(FLAG, [...release], {
      ...flagAnswers,
      [`DELETE ${ORG}/flags/new_gateway`]: null,
      [`GET ${ORG}/flags`]: page(),
      [`GET ${PRODUCTION}/flags`]: page(),
    });
    await userEvent.click(await button("Archive flag"));
    expect(api.changes()).toEqual([]);
    await userEvent.click(await button("Archive in all environments"));
    expect(await screen.findByText("No feature flags yet")).toBeVisible();
    expect(api.changes()).toHaveLength(1);
  });
});

describe("history", () => {
  const version = (number: number, percentage: number) => ({
    version: number,
    change_type: "flag_updated",
    flag_key: "new_gateway",
    restored_version: null,
    created_at: "2026-12-30T10:00:00Z",
    snapshot: { flags: { new_gateway: { rollout_percentage: percentage } } },
  });
  const answers = {
    [`GET ${PRODUCTION}/versions/2`]: version(2, 20),
    [`GET ${PRODUCTION}/versions/1`]: version(1, 10),
    [`GET ${PRODUCTION}/configuration`]: version(5, 90),
  };

  test("rollback asks first and names the version it was decided on", async () => {
    const api = open(`${PRODUCTION}/history/2`, ["view", "edit", "release"], {
      ...answers,
      [`POST ${PRODUCTION}/rollback`]: {
        version: 6,
        restored_version: 2,
        differences: [{ flag_key: "late", reason: "created_later" }],
      },
    });
    await userEvent.click(await button("Roll back to version 2"));
    expect(api.changes()).toEqual([]);
    await userEvent.click(await button("Roll back"));
    expect(await screen.findByText(/active again, as version 6/)).toBeVisible();
    expect(screen.getByText(/created later, so it is now switched off/)).toBeVisible();
    expect(api.changes()[0]?.body).toEqual({ version: 2, expected_version: 5 });
  });

  test("shows what changed, but no rollback without permission", async () => {
    open(`${PRODUCTION}/history/2`, ["view", "edit"], answers);
    expect(await screen.findByText("Compared with the current version (5)")).toBeVisible();
    for (const value of ["10", "90"]) expect(screen.getByText(value)).toBeVisible();
    expect(screen.queryByRole("button", { name: /Roll back/ })).toBeNull();
  });
});

describe("audit log and connections", () => {
  test("the audit log is only for administrators", async () => {
    open(`${ORG}/audit-log`, ["view", "edit", "release"], {});
    expect(await screen.findByText(/Only administrators/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "Audit log" })).toBeNull();
  });

  test("the audit log is shown in pages", async () => {
    const entry = (id: number) => ({
      id: `${id}`,
      created_at: "2026-12-30T10:00:00Z",
      actor_email: id ? "sam@example.com" : null,
      action: "flag.created",
      resource_type: "flag",
      resource_id: `flag_${id}`,
      details: {},
    });
    open(`${ORG}/audit-log`, ["view", "administer"], {
      [`GET ${ORG}/audit-log`]: (url: string) => ({
        items: [entry(url.includes("offset=25") ? 0 : 30)],
        total: 26,
      }),
    });
    expect(await screen.findByText("flag_30")).toBeVisible();
    await userEvent.click(await button("Older"));
    expect(await screen.findByText("System")).toBeVisible();
    expect(await button("Older")).toBeDisabled();
  });

  test("old connection data is marked when an update fails", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const path = `GET ${PRODUCTION}/sdk-connections`;
      const connection = { id: "c", connected_at: "2026-12-30T10:00:00Z" };
      const api = open(`${PRODUCTION}/connections`, ["view"], {
        [path]: {
          latest_version: 4,
          items: [
            { ...connection, api_key_name: "Orders", announced_version: 4 },
            { ...connection, id: "d", api_key_name: "Payments", announced_version: 3 },
          ],
        },
      });
      expect((await screen.findByText("Orders")).closest("tr")).toHaveTextContent("Up to date");
      expect(screen.getByText("Payments").closest("tr")).toHaveTextContent("Updating");
      api.answer(path, new Failure(403, "Temporarily unavailable"));
      await vi.advanceTimersByTimeAsync(5500);
      expect(await screen.findByText(/may be out of date/)).toBeVisible();
      expect(screen.getByText("Orders")).toBeVisible();
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("organizations and environments", () => {
  test("an administrator creates the first organization", async () => {
    const api = open("/", [], {
      "GET /auth/me": user([], true),
      "GET /organizations": page(),
      "POST /organizations": new Failure(409, "This key is taken"),
    });
    expect(await screen.findByText("No organizations yet")).toBeVisible();
    await userEvent.type(screen.getByLabelText("Name"), "Acme");
    await userEvent.type(screen.getByLabelText("Key"), "acme");
    await userEvent.click(await button("Create organization"));
    expect(await screen.findByRole("alert")).toHaveTextContent("This key is taken");
    expect(api.changes()[0]?.body).toEqual({ name: "Acme", key: "acme" });
  });

  test("switching the environment keeps the section", async () => {
    const versions = (n: number) =>
      page({
        version: n,
        change_type: "environment_created",
        flag_key: null,
        restored_version: null,
        created_at: "2026-12-30T10:00:00Z",
      });
    open(`${PRODUCTION}/history`, ["view"], {
      [`GET ${PRODUCTION}/versions`]: versions(9),
      [`GET ${ORG}/environments/staging/versions`]: versions(3),
    });
    expect(await screen.findByText("Version 9")).toBeVisible();
    await userEvent.selectOptions(screen.getByLabelText("Environment"), "staging");
    expect(await screen.findByText("Version 3")).toBeVisible();
  });

  test("an organization of others is not found", async () => {
    open("/organizations/other/audit-log", ["view"], {
      "GET /organizations/other/environments": new Failure(404, "Organization not found"),
    });
    expect(await screen.findByText("Organization not found")).toBeVisible();
  });
});
