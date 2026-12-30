import { useState } from "react";
import { Link } from "react-router";

import { useVersions } from "../api/queries";
import { Badge, Loaded, PageTitle, Pager, Table, linkStyle } from "../components/ui";
import { CHANGES, formatDate } from "../logic/text";
import { useEnvironment } from "./access";

const LIMIT = 20;

export function HistoryPage() {
  const { organization, environment } = useEnvironment();
  const [offset, setOffset] = useState(0);
  return (
    <>
      <PageTitle title="Configuration history" />
      <Loaded query={useVersions(organization.id, environment.key, LIMIT, offset)}>
        {({ items, total }) => (
          <>
            <Table columns={["Version", "Change", "Flag", "When"]}>
              {items.map((item, index) => (
                <tr key={item.version}>
                  <td>
                    <Link to={String(item.version)} className={`font-medium ${linkStyle}`}>
                      Version {item.version}
                    </Link>{" "}
                    {offset === 0 && index === 0 && <Badge color="green">Current</Badge>}
                  </td>
                  <td>
                    {CHANGES[item.change_type]}
                    {item.restored_version !== null && ` to version ${item.restored_version}`}
                  </td>
                  <td className="font-mono break-all">{item.flag_key ?? "–"}</td>
                  <td>{formatDate(item.created_at)}</td>
                </tr>
              ))}
            </Table>
            <Pager offset={offset} limit={LIMIT} total={total} onChange={setOffset} />
          </>
        )}
      </Loaded>
    </>
  );
}
