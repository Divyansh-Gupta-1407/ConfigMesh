import type { FlagDifference } from "../logic/differences";
import { formatValue } from "../logic/values";
import { Badge } from "./ui";

const FIELDS: Record<string, string> = {
  enabled: "On",
  value: "Value",
  default_value: "Value when off",
  rollout_percentage: "Rollout percentage",
  rules: "Targeting rules",
};
const KINDS = { added: "green", removed: "amber", changed: "slate" } as const;

function Value({ value }: { value: unknown }) {
  return (
    <pre className="max-h-80 overflow-auto rounded bg-slate-100 p-2 text-xs whitespace-pre-wrap">
      {value === undefined ? "–" : formatValue(value)}
    </pre>
  );
}

export function Differences({
  differences,
  labels,
}: {
  differences: FlagDifference[];
  labels: [string, string];
}) {
  if (differences.length === 0) {
    return (
      <p className="text-sm text-slate-600">
        No visible differences. Changes to sensitive values are never shown.
      </p>
    );
  }
  return (
    <ul className="space-y-4">
      {differences.map(({ flagKey, kind, fields }) => (
        <li key={flagKey} className="rounded-md border border-slate-200 p-4">
          <p className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm font-medium break-all">{flagKey}</span>
            <Badge color={KINDS[kind]}>{kind}</Badge>
          </p>
          {fields.map(({ field, before, after }) => (
            <div key={field} className="mt-3">
              <p className="text-sm font-medium">{FIELDS[field] ?? field}</p>
              <div className="mt-1 grid gap-2 sm:grid-cols-2">
                <div>
                  <p className="text-xs text-slate-600">{labels[0]}</p>
                  <Value value={before} />
                </div>
                <div>
                  <p className="text-xs text-slate-600">{labels[1]}</p>
                  <Value value={after} />
                </div>
              </div>
            </div>
          ))}
        </li>
      ))}
    </ul>
  );
}
