import { useState, type SubmitEvent } from "react";
import { Link, useNavigate } from "react-router";

import { useCreateFlag } from "../api/queries";
import type { ValueType } from "../api/types";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  ErrorAlert,
  Field,
  PageTitle,
  buttonStyle,
} from "../components/ui";
import { ValueField } from "../components/value-field";
import { VALUE_TYPES, checkKey, findProblem, parseValue } from "../logic/values";
import { useEnvironment } from "./access";

export function NewFlagPage() {
  const { organization, environment, may } = useEnvironment();
  const navigate = useNavigate();
  const create = useCreateFlag(organization.id);
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [description, setDescription] = useState("");
  const [type, setType] = useState<ValueType>("boolean");
  const [defaultText, setDefaultText] = useState("");
  const [sensitive, setSensitive] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  if (!may("edit")) return <Alert kind="info">Your role does not allow creating flags.</Alert>;

  const keyProblem = findProblem(() => checkKey(key));
  const isBoolean = type === "boolean";
  const valueProblem = isBoolean ? undefined : findProblem(() => parseValue(type, defaultText));
  const flags = `/organizations/${organization.id}/environments/${environment.key}/flags`;

  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (keyProblem || valueProblem) return;
    create.mutate(
      {
        key,
        name,
        description,
        value_type: type,
        sensitive: sensitive && !isBoolean,
        ...(isBoolean ? {} : { default_value: parseValue(type, defaultText) }),
      },
      { onSuccess: () => void navigate(`${flags}/${key}`) },
    );
  };
  return (
    <>
      <PageTitle title="New flag" />
      <Card>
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
              hint="Applications use this, for example new_payment_gateway. It cannot be changed later."
              problem={submitted ? keyProblem : undefined}
            >
              {(props) => (
                <input {...props} value={key} onChange={(event) => setKey(event.target.value)} />
              )}
            </Field>
          </div>
          <Field label="Description">
            {(props) => (
              <textarea
                {...props}
                rows={2}
                maxLength={2000}
                value={description}
                onChange={(event) => setDescription(event.target.value)}
              />
            )}
          </Field>
          <Field label="Type" hint="It cannot be changed later.">
            {(props) => (
              <select
                {...props}
                value={type}
                onChange={(event) => setType(event.target.value as ValueType)}
              >
                {Object.entries(VALUE_TYPES).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            )}
          </Field>
          {!isBoolean && (
            <>
              <ValueField
                type={type}
                label="Value when off"
                hint="For users who do not receive the flag. You choose the other value next."
                problem={submitted ? valueProblem : undefined}
                text={defaultText}
                onChange={setDefaultText}
              />
              <Checkbox
                label="Sensitive"
                hint="The values are encrypted and never shown again; only applications receive them. It cannot be changed later."
                checked={sensitive}
                onChange={(event) => setSensitive(event.target.checked)}
              />
            </>
          )}
          <p className="text-sm text-slate-600">
            The flag is created in every environment and starts switched off.
          </p>
          <ErrorAlert error={create.error} />
          <div className="flex gap-2">
            <Button type="submit" disabled={create.isPending}>
              Create flag
            </Button>
            <Link to={flags} className={buttonStyle("secondary")}>
              Cancel
            </Link>
          </div>
        </form>
      </Card>
    </>
  );
}
