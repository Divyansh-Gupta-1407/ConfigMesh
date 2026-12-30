import { useState } from "react";
import { Link } from "react-router";

import { useFlags } from "../api/queries";
import type { FlagState } from "../api/types";
import {
  Badge,
  Empty,
  Loaded,
  PageTitle,
  Table,
  buttonStyle,
  inputStyle,
  linkStyle,
} from "../components/ui";
import { VALUE_TYPES } from "../logic/values";
import { useEnvironment } from "./access";

function describeAudience({ enabled, rollout_percentage, rules }: FlagState): string {
  if (!enabled) return "Nobody";
  const share = `${rollout_percentage}% of users`;
  if (rules.length === 0) return share;
  return `${rules.length} ${rules.length === 1 ? "rule" : "rules"}, then ${share}`;
}

export function FlagsPage() {
  const { organization, environment, may } = useEnvironment();
  const [search, setSearch] = useState("");
  const query = useFlags(organization.id, environment.key);
  return (
    <>
      <PageTitle title="Feature flags">
        {may("edit") && (
          <Link to="../new-flag" relative="path" className={buttonStyle()}>
            New flag
          </Link>
        )}
      </PageTitle>
      <Loaded query={query}>
        {(all) => {
          if (all.length === 0)
            return (
              <Empty title="No feature flags yet">
                {may("edit") ? "Create the first one with “New flag”." : "Nothing to show."}
              </Empty>
            );
          const text = search.trim().toLowerCase();
          const flags = all.filter(
            ({ flag }) => flag.key.includes(text) || flag.name.toLowerCase().includes(text),
          );
          return (
            <>
              <input
                type="search"
                aria-label="Search flags"
                placeholder="Search by name or key"
                className={`${inputStyle} mb-4 max-w-sm`}
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
              {flags.length === 0 ? (
                <Empty title="No flag matches your search." />
              ) : (
                <Table columns={["Flag", "Type", "Status", "Who receives it"]}>
                  {flags.map(({ flag, state }) => (
                    <tr key={flag.id}>
                      <td>
                        <Link to={flag.key} className={`font-medium ${linkStyle}`}>
                          {flag.name}
                        </Link>
                        <div className="font-mono text-xs break-all text-slate-600">{flag.key}</div>
                      </td>
                      <td>
                        {VALUE_TYPES[flag.value_type]}{" "}
                        {flag.sensitive && <Badge color="amber">Sensitive</Badge>}
                      </td>
                      <td>
                        <Badge color={state.enabled ? "green" : "slate"}>
                          {state.enabled ? "On" : "Off"}
                        </Badge>
                      </td>
                      <td>{describeAudience(state)}</td>
                    </tr>
                  ))}
                </Table>
              )}
            </>
          );
        }}
      </Loaded>
    </>
  );
}
