import { useState } from "react";

import { useAuditLog } from "../api/queries";
import { Alert, Empty, Loaded, PageTitle, Pager, Table } from "../components/ui";
import { formatDate } from "../logic/text";
import { useOrganization } from "./access";

const LIMIT = 25;

function AuditLog({ organizationId }: { organizationId: string }) {
  const [offset, setOffset] = useState(0);
  return (
    <Loaded query={useAuditLog(organizationId, LIMIT, offset)}>
      {({ items, total }) =>
        total === 0 ? (
          <Empty title="Nothing has been recorded yet." />
        ) : (
          <>
            <Table columns={["When", "Who", "Action", "What", "Details"]}>
              {items.map((entry) => (
                <tr key={entry.id}>
                  <td className="whitespace-nowrap">{formatDate(entry.created_at)}</td>
                  <td className="break-all">{entry.actor_email ?? "System"}</td>
                  <td className="font-mono">{entry.action}</td>
                  <td className="font-mono break-all">{entry.resource_id}</td>
                  <td>
                    {Object.keys(entry.details).length > 0 && (
                      <details>
                        <summary className="text-indigo-700">Show</summary>
                        <pre className="mt-2 max-w-md overflow-auto text-xs whitespace-pre-wrap">
                          {JSON.stringify(entry.details, null, 2)}
                        </pre>
                      </details>
                    )}
                  </td>
                </tr>
              ))}
            </Table>
            <Pager offset={offset} limit={LIMIT} total={total} onChange={setOffset} />
          </>
        )
      }
    </Loaded>
  );
}

export function AuditLogPage() {
  const { organization, may } = useOrganization();
  return (
    <>
      <PageTitle title="Audit log" />
      {may("administer") ? (
        <AuditLog organizationId={organization.id} />
      ) : (
        <Alert kind="info">Only administrators of this organization can see the audit log.</Alert>
      )}
    </>
  );
}
