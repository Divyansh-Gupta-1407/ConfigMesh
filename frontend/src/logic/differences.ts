/** Comparison of two versions of an environment's configuration. */

export interface FieldDifference {
  field: string;
  before: unknown;
  after: unknown;
}
export interface FlagDifference {
  flagKey: string;
  kind: "added" | "removed" | "changed";
  fields: FieldDifference[];
}

type Flags = Record<string, Record<string, unknown>>;
type Snapshot = Record<string, unknown>;

// A Map, because a flag can have a key such as `constructor`, which every object seems to have.
const flagsOf = (snapshot: Snapshot) => new Map(Object.entries((snapshot.flags ?? {}) as Flags));

/** One fixed text per value, whatever the order of an object's keys. */
function canonical(value: unknown): string {
  return JSON.stringify(value, (_, item: unknown) =>
    item !== null && typeof item === "object" && !Array.isArray(item)
      ? Object.fromEntries(Object.entries(item).sort(([a], [b]) => (a < b ? -1 : 1)))
      : item,
  );
}

export function compareSnapshots(before: Snapshot, after: Snapshot): FlagDifference[] {
  const [old, new_] = [flagsOf(before), flagsOf(after)];
  const keys = [...new Set([...old.keys(), ...new_.keys()])].sort();
  return keys.flatMap((flagKey): FlagDifference[] => {
    const [a, b] = [old.get(flagKey), new_.get(flagKey)];
    if (!a) return [{ flagKey, kind: "added", fields: [] }];
    if (!b) return [{ flagKey, kind: "removed", fields: [] }];
    const fields = [...new Set([...Object.keys(a), ...Object.keys(b)])]
      .filter((field) => canonical(a[field]) !== canonical(b[field]))
      .map((field) => ({ field, before: a[field], after: b[field] }));
    return fields.length ? [{ flagKey, kind: "changed", fields }] : [];
  });
}
