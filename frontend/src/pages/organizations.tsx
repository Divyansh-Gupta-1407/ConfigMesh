import { useState, type SubmitEvent } from "react";
import { Link, useNavigate } from "react-router";

import { useCreateOrganization, useCurrentUser, useOrganizations } from "../api/queries";
import {
  Button,
  Card,
  Empty,
  ErrorAlert,
  Field,
  Loaded,
  PageTitle,
  Table,
  linkStyle,
} from "../components/ui";
import { checkKey, findProblem } from "../logic/values";

function CreateOrganization() {
  const navigate = useNavigate();
  const create = useCreateOrganization();
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const problem = findProblem(() => checkKey(key));

  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (problem) return;
    create.mutate(
      { name, key },
      { onSuccess: (organization) => void navigate(`/organizations/${organization.id}`) },
    );
  };
  return (
    <Card title="New organization">
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name">
            {(props) => (
              <input
                {...props}
                required
                maxLength={200}
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            )}
          </Field>
          <Field
            label="Key"
            hint="A short identifier, such as acme. It cannot be changed later."
            problem={submitted ? problem : undefined}
          >
            {(props) => (
              <input {...props} value={key} onChange={(event) => setKey(event.target.value)} />
            )}
          </Field>
        </div>
        <ErrorAlert error={create.error} />
        <Button type="submit" disabled={create.isPending}>
          Create organization
        </Button>
      </form>
    </Card>
  );
}

export function OrganizationsPage() {
  const { data: me } = useCurrentUser();
  const isAdministrator = me?.user.platform_administrator ?? false;
  return (
    <>
      <PageTitle title="Organizations" />
      <Loaded query={useOrganizations()}>
        {(organizations) =>
          organizations.length === 0 ? (
            <Empty title="No organizations yet">
              {isAdministrator
                ? "Create the first one below."
                : "Ask an administrator to add you to one."}
            </Empty>
          ) : (
            <Table columns={["Name", "Key"]}>
              {organizations.map(({ id, name, key }) => (
                <tr key={id}>
                  <td>
                    <Link to={`/organizations/${id}`} className={linkStyle}>
                      {name}
                    </Link>
                  </td>
                  <td className="font-mono">{key}</td>
                </tr>
              ))}
            </Table>
          )
        }
      </Loaded>
      {isAdministrator && (
        <div className="mt-6">
          <CreateOrganization />
        </div>
      )}
    </>
  );
}
