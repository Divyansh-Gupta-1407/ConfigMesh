import { useState, type SubmitEvent } from "react";
import { Link } from "react-router";

import { useCreateEnvironment, useUpdateEnvironment } from "../api/queries";
import type { Environment } from "../api/types";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  Empty,
  ErrorAlert,
  Field,
  PageTitle,
  linkStyle,
} from "../components/ui";
import { checkKey, findProblem } from "../logic/values";
import { useOrganization } from "./access";

const PROTECTED_HINT = "Only release managers and administrators can change flags here.";

function CreateEnvironment({ organizationId }: { organizationId: string }) {
  const create = useCreateEnvironment(organizationId);
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [isProtected, setProtected] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const problem = findProblem(() => checkKey(key));

  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (problem) return;
    create.mutate(
      { name, key, protected: isProtected },
      {
        onSuccess: () => {
          setName("");
          setKey("");
          setProtected(false);
          setSubmitted(false);
        },
      },
    );
  };
  return (
    <Card title="New environment">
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
            hint="A short identifier, such as production. It cannot be changed later."
            problem={submitted ? problem : undefined}
          >
            {(props) => (
              <input {...props} value={key} onChange={(event) => setKey(event.target.value)} />
            )}
          </Field>
        </div>
        <Checkbox
          label="Protected"
          hint={PROTECTED_HINT}
          checked={isProtected}
          onChange={(event) => setProtected(event.target.checked)}
        />
        <ErrorAlert error={create.error} />
        <Button type="submit" disabled={create.isPending}>
          Create environment
        </Button>
      </form>
    </Card>
  );
}

function EditEnvironment({
  environment,
  onClose,
}: {
  environment: Environment;
  onClose: () => void;
}) {
  const update = useUpdateEnvironment(environment.organization_id, environment.key);
  const [name, setName] = useState(environment.name);
  const [isProtected, setProtected] = useState(environment.protected);
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    update.mutate({ name, protected: isProtected }, { onSuccess: onClose });
  };
  return (
    <form onSubmit={submit} className="mt-4 space-y-4">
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
      <Checkbox
        label="Protected"
        hint={PROTECTED_HINT}
        checked={isProtected}
        onChange={(event) => setProtected(event.target.checked)}
      />
      <ErrorAlert error={update.error} />
      <div className="flex gap-2">
        <Button type="submit" disabled={update.isPending}>
          Save
        </Button>
        <Button tone="secondary" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

export function EnvironmentsPage() {
  const { organization, environments, may } = useOrganization();
  const [editing, setEditing] = useState<string>();
  return (
    <>
      <PageTitle title="Environments" />
      {environments.length === 0 ? (
        <Empty title="No environments yet">
          {may("administer")
            ? "Create the first one below, for example development or production."
            : "Ask an administrator of this organization to create one."}
        </Empty>
      ) : (
        <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
          {environments.map((environment) => (
            <li key={environment.id} className="p-4">
              <div className="flex flex-wrap items-center gap-3">
                <Link to={`${environment.key}/flags`} className={`font-medium ${linkStyle}`}>
                  {environment.name}
                </Link>
                <span className="font-mono text-sm text-slate-600">{environment.key}</span>
                {environment.protected && <Badge color="amber">Protected</Badge>}
                {may("administer") && editing !== environment.id && (
                  <span className="ml-auto">
                    <Button
                      tone="secondary"
                      aria-label={`Edit ${environment.name}`}
                      onClick={() => setEditing(environment.id)}
                    >
                      Edit
                    </Button>
                  </span>
                )}
              </div>
              {editing === environment.id && (
                <EditEnvironment environment={environment} onClose={() => setEditing(undefined)} />
              )}
            </li>
          ))}
        </ul>
      )}
      {may("administer") && (
        <div className="mt-6">
          <CreateEnvironment organizationId={organization.id} />
        </div>
      )}
    </>
  );
}
