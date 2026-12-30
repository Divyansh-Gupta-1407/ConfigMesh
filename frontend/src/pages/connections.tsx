import { useConnections } from "../api/queries";
import { Badge, Empty, Loaded, PageTitle, Table } from "../components/ui";
import { formatDate } from "../logic/text";
import { useEnvironment } from "./access";

export function ConnectionsPage() {
  const { organization, environment } = useEnvironment();
  return (
    <>
      <PageTitle title="SDK connections" />
      <p className="mb-4 text-sm text-slate-600">
        Applications that currently receive changes automatically. Updated every few seconds.
      </p>
      <Loaded query={useConnections(organization.id, environment.key)}>
        {({ latest_version, items }) =>
          items.length === 0 ? (
            <Empty title="No application is connected">
              Applications connect with an API key of this environment. Those that do not use
              automatic updates are not listed.
            </Empty>
          ) : (
            <>
              <p className="mb-3 text-sm">
                <strong>{items.length}</strong> connected · current version{" "}
                <strong>{latest_version}</strong>
              </p>
              <Table columns={["API key", "Connected since", "Newest version announced", "Status"]}>
                {items.map((item) => (
                  <tr key={item.id}>
                    <td className="font-medium">{item.api_key_name}</td>
                    <td>{formatDate(item.connected_at)}</td>
                    <td>{item.announced_version}</td>
                    <td>
                      {item.announced_version >= latest_version ? (
                        <Badge color="green">Up to date</Badge>
                      ) : (
                        <Badge color="amber">Updating</Badge>
                      )}
                    </td>
                  </tr>
                ))}
              </Table>
            </>
          )
        }
      </Loaded>
    </>
  );
}
