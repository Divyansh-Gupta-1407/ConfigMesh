import type { Operator } from "../api/types";
import {
  MAX_DEPTH,
  MAX_RULES,
  OPERATORS,
  formatsOf,
  newComparison,
  newGroup,
  newRule,
  takesList,
  withFormat,
  withOperator,
  type ComparisonDraft,
  type ConditionDraft,
  type Format,
  type GroupDraft,
  type Problems,
  type RuleDraft,
} from "../logic/rules";
import { Button, Field, inputStyle } from "./ui";

const FORMATS: Record<Format, string> = {
  text: "text",
  number: "number",
  boolean: "true/false",
  json: "JSON list",
};

function replace<Item extends { id: number }>(items: Item[], next: Item): Item[] {
  return items.map((item) => (item.id === next.id ? next : item));
}
function without<Item extends { id: number }>(items: Item[], id: number): Item[] {
  return items.filter((item) => item.id !== id);
}

function Problem({ text }: { text: string | undefined }) {
  return text && <p className="mt-1 text-xs text-red-700">{text}</p>;
}

function ComparisonEditor({
  draft,
  problems,
  onChange,
  onRemove,
}: {
  draft: ComparisonDraft;
  problems: Problems;
  onChange: (draft: ComparisonDraft) => void;
  onRemove: () => void;
}) {
  const value = {
    "aria-label": "Value",
    "aria-invalid": problems[`value-${draft.id}`] !== undefined,
    className: inputStyle,
    value: draft.text,
  };
  const setText = (text: string) => onChange({ ...draft, text });
  const formats = formatsOf(draft);
  return (
    <div className="grid items-start gap-2 sm:grid-cols-[1fr_auto_auto_1fr_auto]">
      <div>
        <input
          aria-label="Attribute"
          aria-invalid={problems[`attribute-${draft.id}`] !== undefined}
          className={inputStyle}
          placeholder="country or user_id"
          value={draft.attribute}
          onChange={(event) => onChange({ ...draft, attribute: event.target.value })}
        />
        <Problem text={problems[`attribute-${draft.id}`]} />
      </div>
      <select
        aria-label="Comparison"
        className={inputStyle}
        value={draft.operator}
        onChange={(event) => onChange(withOperator(draft, event.target.value as Operator))}
      >
        {Object.entries(OPERATORS).map(([operator, label]) => (
          <option key={operator} value={operator}>
            {label}
          </option>
        ))}
      </select>
      <select
        aria-label="Value type"
        className={inputStyle}
        disabled={formats.length === 1}
        value={draft.format}
        onChange={(event) => onChange(withFormat(draft, event.target.value as Format))}
      >
        {formats.map((format) => (
          <option key={format} value={format}>
            {FORMATS[format]}
          </option>
        ))}
      </select>
      <div>
        {takesList(draft.operator) ? (
          <textarea
            {...value}
            rows={3}
            placeholder={draft.format === "json" ? '["a", 1]' : "One value per line"}
            onChange={(event) => setText(event.target.value)}
          />
        ) : draft.format === "boolean" ? (
          <select {...value} onChange={(event) => setText(event.target.value)}>
            <option>true</option>
            <option>false</option>
          </select>
        ) : (
          <input {...value} onChange={(event) => setText(event.target.value)} />
        )}
        <Problem text={problems[`value-${draft.id}`]} />
      </div>
      <Button tone="secondary" aria-label="Remove condition" onClick={onRemove}>
        ✕
      </Button>
    </div>
  );
}

function GroupEditor({
  draft,
  depth,
  problems,
  onChange,
  onRemove,
}: {
  draft: GroupDraft;
  depth: number;
  problems: Problems;
  onChange: (draft: GroupDraft) => void;
  onRemove?: () => void;
}) {
  const setItems = (items: ConditionDraft[]) => onChange({ ...draft, items });
  return (
    <div
      role="group"
      aria-label="Conditions"
      className="space-y-3 border-l-2 border-indigo-200 pl-4"
    >
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span>Match</span>
        <select
          aria-label="How conditions combine"
          className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm"
          value={draft.kind}
          onChange={(event) =>
            onChange({ ...draft, kind: event.target.value as GroupDraft["kind"] })
          }
        >
          <option value="all">all (AND)</option>
          <option value="any">any (OR)</option>
        </select>
        <span>of these conditions:</span>
      </div>
      {draft.items.map((item) => {
        const shared = { problems, onRemove: () => setItems(without(draft.items, item.id)) };
        const change = (next: ConditionDraft) => setItems(replace(draft.items, next));
        return item.kind === "comparison" ? (
          <ComparisonEditor key={item.id} draft={item} onChange={change} {...shared} />
        ) : (
          <GroupEditor key={item.id} draft={item} depth={depth + 1} onChange={change} {...shared} />
        );
      })}
      <Problem text={problems[`group-${draft.id}`]} />
      <div className="flex flex-wrap gap-2">
        <Button tone="secondary" onClick={() => setItems([...draft.items, newComparison()])}>
          Add condition
        </Button>
        {/* A new group and the condition inside it are two levels deeper. */}
        {depth + 2 <= MAX_DEPTH && (
          <Button tone="secondary" onClick={() => setItems([...draft.items, newGroup()])}>
            Add group
          </Button>
        )}
        {onRemove && (
          <Button tone="secondary" onClick={onRemove}>
            Remove group
          </Button>
        )}
      </div>
    </div>
  );
}

export function RulesEditor({
  rules,
  problems,
  onChange,
}: {
  rules: RuleDraft[];
  problems: Problems;
  onChange: (rules: RuleDraft[]) => void;
}) {
  const move = (index: number, step: number) => {
    const next = [...rules];
    next.splice(index + step, 0, ...next.splice(index, 1));
    onChange(next);
  };
  return (
    <div className="space-y-4">
      {rules.length === 0 && (
        <p className="text-sm text-slate-600">
          No rules. The rollout percentage above applies to everyone.
        </p>
      )}
      <ol className="space-y-4">
        {rules.map((rule, index) => (
          <li
            key={rule.id}
            aria-label={`Rule ${index + 1}`}
            className="space-y-4 rounded-md border border-slate-200 bg-slate-50 p-4"
          >
            <div className="flex flex-wrap items-start gap-3">
              <div className="min-w-40 flex-1">
                <Field label="Rule name" problem={problems[`key-${rule.id}`]}>
                  {(props) => (
                    <input
                      {...props}
                      value={rule.key}
                      onChange={(event) =>
                        onChange(replace(rules, { ...rule, key: event.target.value }))
                      }
                    />
                  )}
                </Field>
              </div>
              <div className="w-40">
                <Field label="Rollout for matches (%)" problem={problems[`percentage-${rule.id}`]}>
                  {(props) => (
                    <input
                      {...props}
                      inputMode="numeric"
                      value={rule.percentage}
                      onChange={(event) =>
                        onChange(replace(rules, { ...rule, percentage: event.target.value }))
                      }
                    />
                  )}
                </Field>
              </div>
              <div className="flex gap-2 pt-6">
                <Button
                  tone="secondary"
                  aria-label="Move rule up"
                  disabled={index === 0}
                  onClick={() => move(index, -1)}
                >
                  ↑
                </Button>
                <Button
                  tone="secondary"
                  aria-label="Move rule down"
                  disabled={index === rules.length - 1}
                  onClick={() => move(index, 1)}
                >
                  ↓
                </Button>
                <Button tone="secondary" onClick={() => onChange(without(rules, rule.id))}>
                  Remove rule
                </Button>
              </div>
            </div>
            <GroupEditor
              draft={rule.condition}
              depth={1}
              problems={problems}
              onChange={(condition) => onChange(replace(rules, { ...rule, condition }))}
            />
          </li>
        ))}
      </ol>
      <Button
        tone="secondary"
        disabled={rules.length >= MAX_RULES}
        onClick={() => onChange([...rules, newRule(rules)])}
      >
        Add rule
      </Button>
    </div>
  );
}
