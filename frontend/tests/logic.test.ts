import { describe, expect, test } from "vitest";

import { describeProblem } from "../src/api/client";
import type { Rule } from "../src/api/types";
import { compareSnapshots } from "../src/logic/differences";
import {
  draftRules,
  newRule,
  readRules,
  withFormat,
  withOperator,
  type ComparisonDraft,
} from "../src/logic/rules";
import { checkKey, findProblem, parsePercentage, parseValue } from "../src/logic/values";

describe("values", () => {
  test.each([
    ["number", " -1.5 ", -1.5],
    ["string", " kept ", " kept "],
    ["json", '{"a": [1]}', { a: [1] }],
  ] as const)("%s %j is read", (type, text, value) => {
    expect(parseValue(type, text)).toEqual(value);
  });

  test.each([
    ["number", ""],
    ["number", "12a"],
    ["number", "Infinity"],
    ["number", "9007199254740993"],
    ["json", "{"],
    ["json", "null"],
    ["json", "5"],
  ] as const)("%s %j is refused", (type, text) => {
    expect(findProblem(() => parseValue(type, text))).toBeTruthy();
  });

  test("percentages are whole numbers from 0 to 100", () => {
    expect(["0", "20", "100"].map(parsePercentage)).toEqual([0, 20, 100]);
    for (const text of ["", "101", "-1", "2.5", "1e1"])
      expect(findProblem(() => parsePercentage(text))).toBeTruthy();
  });

  test("keys follow the backend's format", () => {
    expect(findProblem(() => checkKey("new_gateway-2"))).toBeUndefined();
    for (const key of ["", "New", "2x", "a b", "a".repeat(101)])
      expect(findProblem(() => checkKey(key))).toBeTruthy();
  });
});

describe("rules", () => {
  const comparison = (operator: string, value: unknown) =>
    ({ attribute: "x", operator, value }) as Rule["condition"];

  test("every kind of rule survives editing unchanged", () => {
    const conditions: Rule["condition"][] = [
      { any: [comparison("equals", "5"), comparison("equals", 5), comparison("equals", true)] },
      { all: [comparison("in", ["a", "b"]), { any: [comparison("not_in", [1, 2])] }] },
      { all: [comparison("in", ["a", 1, false]), comparison("in", ["two\nlines", " space "])] },
      { all: [comparison("equals", ""), comparison("in", [""]), comparison("less_than", -0.5)] },
    ];
    const rules = conditions.map((condition, index) => ({
      key: `rule-${index}`,
      condition,
      rollout_percentage: index,
    }));
    expect(readRules(draftRules(rules))).toEqual({ rules, problems: {} });
  });

  test("a single comparison becomes a group with the same meaning", () => {
    const rule = { key: "a", condition: comparison("equals", "IN"), rollout_percentage: 100 };
    expect(readRules(draftRules([rule])).rules[0]?.condition).toEqual({
      all: [comparison("equals", "IN")],
    });
  });

  test("each faulty field gets its own problem", () => {
    const rule = newRule([]);
    const copy = { ...newRule([]), key: rule.key, percentage: "200" };
    copy.condition = { ...copy.condition, items: [] };
    const { problems } = readRules([rule, copy]);
    const attribute = rule.condition.items[0]?.id ?? 0;
    expect(Object.keys(problems).sort()).toEqual(
      [
        `attribute-${attribute}`,
        `group-${copy.condition.id}`,
        `key-${copy.id}`,
        `key-${rule.id}`,
        `percentage-${copy.id}`,
      ].sort(),
    );
  });

  test("changing the operator keeps the format possible", () => {
    const draft: ComparisonDraft = {
      id: 1,
      kind: "comparison",
      attribute: "x",
      operator: "in",
      format: "text",
      text: "a\nb",
    };
    expect(withOperator(draft, "equals")).toMatchObject({ format: "text", text: "a" });
    expect(withOperator(draft, "less_than").format).toBe("number");
    expect(withOperator({ ...draft, format: "json" }, "equals").format).toBe("text");
    expect(withFormat(draft, "boolean").text).toBe("true");
  });
});

describe("differences", () => {
  const snapshot = (flags: object) => ({ schema_version: 1, flags });

  test("added, removed and changed flags are found", () => {
    const before = snapshot({ a: { enabled: true, value: { x: 1, y: 2 } }, b: {}, same: { v: 1 } });
    const after = snapshot({ a: { enabled: false, value: { y: 2, x: 1 } }, c: {}, same: { v: 1 } });
    expect(compareSnapshots(before, after)).toEqual([
      {
        flagKey: "a",
        kind: "changed",
        fields: [{ field: "enabled", before: true, after: false }],
      },
      { flagKey: "b", kind: "removed", fields: [] },
      { flagKey: "c", kind: "added", fields: [] },
    ]);
  });

  test("a flag may be named like a built-in property", () => {
    const [difference] = compareSnapshots(
      snapshot({}),
      snapshot(JSON.parse('{"constructor": {}}') as object),
    );
    expect(difference).toMatchObject({ flagKey: "constructor", kind: "added" });
  });
});

test("API problems become readable messages", () => {
  const detail = [{ loc: ["body", "rules", 0], msg: "Value error, too deep" }];
  expect(describeProblem(422, { detail }, null)).toBe("rules › 0: too deep");
  expect(describeProblem(429, { detail: "Too many attempts" }, "30")).toBe(
    "Too many attempts. Try again in 30 seconds.",
  );
  expect(describeProblem(502, null, null)).toContain("502");
});
