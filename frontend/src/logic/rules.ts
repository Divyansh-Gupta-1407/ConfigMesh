/**
 * Editing targeting rules.
 *
 * While someone types, a rule can be incomplete. So the form edits a draft made of texts, and
 * `readRules` turns it into rules, or reports a problem for each faulty field.
 */
import type { Comparison, Condition, Operator, Rule } from "../api/types";
import { InputError, checkKey, findProblem, parseNumber, parsePercentage } from "./values";

export const OPERATORS: Record<Operator, string> = {
  equals: "is",
  not_equals: "is not",
  in: "is one of",
  not_in: "is none of",
  contains: "contains",
  greater_than: "is greater than",
  greater_than_or_equal: "is at least",
  less_than: "is less than",
  less_than_or_equal: "is at most",
};
const NUMERIC: ReadonlySet<Operator> = new Set<Operator>([
  "greater_than",
  "greater_than_or_equal",
  "less_than",
  "less_than_or_equal",
]);
export const MAX_DEPTH = 5;
export const MAX_RULES = 50;

export const takesList = (operator: Operator) => operator === "in" || operator === "not_in";

/** `json` is for lists that the other formats cannot show, such as ["a", 1]. */
export type Format = "text" | "number" | "boolean" | "json";

export interface ComparisonDraft {
  id: number;
  kind: "comparison";
  attribute: string;
  operator: Operator;
  format: Format;
  /** One value per line if the operator takes a list. */
  text: string;
}
export interface GroupDraft {
  id: number;
  kind: "all" | "any";
  items: ConditionDraft[];
}
export type ConditionDraft = ComparisonDraft | GroupDraft;
export interface RuleDraft {
  id: number;
  key: string;
  percentage: string;
  /** Always a group here, so that a condition can be added. */
  condition: GroupDraft;
}

let lastId = 0;
const newId = () => ++lastId;

export function newComparison(): ComparisonDraft {
  return {
    id: newId(),
    kind: "comparison",
    attribute: "",
    operator: "equals",
    format: "text",
    text: "",
  };
}

export function newGroup(kind: GroupDraft["kind"] = "any"): GroupDraft {
  return { id: newId(), kind, items: [newComparison()] };
}

export function newRule(existing: RuleDraft[]): RuleDraft {
  let number = existing.length + 1;
  while (existing.some((rule) => rule.key === `rule-${number}`)) number++;
  return { id: newId(), key: `rule-${number}`, percentage: "100", condition: newGroup("all") };
}

export function withFormat(draft: ComparisonDraft, format: Format): ComparisonDraft {
  if (format === draft.format) return draft;
  // The field for a single boolean is a choice, which needs a valid start.
  const text = format === "boolean" ? "true" : draft.format === "text" ? draft.text : "";
  return { ...draft, format, text };
}

export function withOperator(draft: ComparisonDraft, operator: Operator): ComparisonDraft {
  let next: ComparisonDraft = { ...draft, operator };
  if (!formatsOf(next).includes(draft.format))
    next = withFormat(next, NUMERIC.has(operator) ? "number" : "text");
  // A single value has only one line.
  if (takesList(draft.operator) && !takesList(operator)) next.text = next.text.split("\n")[0] ?? "";
  return next;
}

/** Which formats make sense for this comparison. */
export function formatsOf(draft: ComparisonDraft): Format[] {
  if (NUMERIC.has(draft.operator)) return ["number"];
  return takesList(draft.operator)
    ? ["text", "number", "boolean", "json"]
    : ["text", "number", "boolean"];
}

// From rules to drafts

function draftValue(value: Comparison["value"]): Pick<ComparisonDraft, "format" | "text"> {
  const values = Array.isArray(value) ? value : [value];
  const types = new Set(values.map((item) => typeof item));
  const type = types.size === 1 ? typeof values[0] : null;
  if (type === "number" || type === "boolean")
    return { format: type, text: values.map(String).join("\n") };
  // A list is edited with one value per line, so its values must fit on a line.
  const fits =
    !Array.isArray(value) ||
    values.every((item) => typeof item === "string" && item === item.trim() && /^.+$/.test(item));
  if (type === "string" && fits) return { format: "text", text: values.join("\n") };
  return { format: "json", text: JSON.stringify(value) };
}

function draftCondition(condition: Condition): ConditionDraft {
  if ("all" in condition)
    return { id: newId(), kind: "all", items: condition.all.map(draftCondition) };
  if ("any" in condition)
    return { id: newId(), kind: "any", items: condition.any.map(draftCondition) };
  const { attribute, operator, value } = condition;
  return { id: newId(), kind: "comparison", attribute, operator, ...draftValue(value) };
}

export function draftRules(rules: Rule[]): RuleDraft[] {
  return rules.map((rule) => {
    const condition = draftCondition(rule.condition);
    return {
      id: newId(),
      key: rule.key,
      percentage: String(rule.rollout_percentage),
      condition:
        condition.kind === "comparison"
          ? { id: newId(), kind: "all", items: [condition] }
          : condition,
    };
  });
}

// From drafts to rules

function parseScalar(format: Format, text: string): string | number | boolean {
  if (format === "number") return parseNumber(text);
  if (format === "boolean") {
    if (text !== "true" && text !== "false") throw new InputError("Use true or false.");
    return text === "true";
  }
  return text;
}

function parseComparisonValue({ operator, format, text }: ComparisonDraft): Comparison["value"] {
  if (!takesList(operator)) return parseScalar(format, text);
  if (format === "json") {
    let value: unknown;
    try {
      value = JSON.parse(text);
    } catch {
      throw new InputError('Enter a JSON list, such as ["a", 1].');
    }
    if (!Array.isArray(value) || value.length === 0)
      throw new InputError('Enter a JSON list, such as ["a", 1].');
    return value as Comparison["value"];
  }
  const lines = text
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line !== "");
  if (lines.length === 0) throw new InputError("Enter at least one value.");
  return lines.map((line) => parseScalar(format, line));
}

/** Problems by field, for example `key-3` for the key of the rule with ID 3. */
export type Problems = Record<string, string>;

export function readRules(drafts: RuleDraft[]): { rules: Rule[]; problems: Problems } {
  const problems: Problems = {};
  const check = (field: string, action: () => void) => {
    const problem = findProblem(action);
    if (problem) problems[field] = problem;
  };

  const readCondition = (draft: ConditionDraft): Condition => {
    if (draft.kind !== "comparison") {
      if (draft.items.length === 0) problems[`group-${draft.id}`] = "Add at least one condition.";
      const items = draft.items.map(readCondition);
      return draft.kind === "all" ? { all: items } : { any: items };
    }
    const { id, attribute, operator } = draft;
    check(`attribute-${id}`, () => {
      if (!/^[A-Za-z_][A-Za-z0-9_.-]{0,99}$/.test(attribute))
        throw new InputError("Enter an attribute name, such as country.");
    });
    let value: Comparison["value"] = "";
    check(`value-${id}`, () => {
      value = parseComparisonValue(draft);
    });
    return { attribute, operator, value };
  };

  const rules = drafts.map((draft): Rule => {
    check(`key-${draft.id}`, () => {
      checkKey(draft.key);
      if (drafts.some((other) => other !== draft && other.key === draft.key))
        throw new InputError("Another rule already has this name.");
    });
    let percentage = 0;
    check(`percentage-${draft.id}`, () => {
      percentage = parsePercentage(draft.percentage);
    });
    return {
      key: draft.key,
      condition: readCondition(draft.condition),
      rollout_percentage: percentage,
    };
  });
  return { rules, problems };
}
