import { useQueryClient } from "@tanstack/react-query";
import { useState, type SubmitEvent } from "react";
import { useNavigate, useParams } from "react-router";

import { ApiError } from "../api/client";
import { useArchiveFlag, useFlag, useUpdateFlag, useUpdateFlagState } from "../api/queries";
import type { Flag, FlagState, FlagStateUpdate, FlagUpdate } from "../api/types";
import { RulesEditor } from "../components/rules-editor";
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  ConfirmDialog,
  ErrorAlert,
  Field,
  Loaded,
  PageTitle,
} from "../components/ui";
import { ValueField } from "../components/value-field";
import { draftRules, readRules } from "../logic/rules";
import {
  VALUE_TYPES,
  findProblem,
  formatValue,
  parsePercentage,
  parseValue,
} from "../logic/values";
import { useEnvironment } from "./access";

const KEEP_HINT = "Hidden because it is sensitive. Leave this empty to keep the current value.";

/** A failed save. If someone else was faster, offer their version instead of overwriting it. */
function SaveError({ error }: { error: Error | null }) {
  const client = useQueryClient();
  if (!(error instanceof ApiError && error.status === 409)) return <ErrorAlert error={error} />;
  return (
    <Alert kind="warning">
      <p>Someone else changed this flag in the meantime, so your changes were not saved.</p>
      <button
        type="button"
        className="mt-1 font-medium underline"
        onClick={() => void client.invalidateQueries({ queryKey: ["flag"] })}
      >
        Discard my changes and load the latest
      </button>
    </Alert>
  );
}

function StateForm({ state, onSave }: { state: FlagState; onSave: (saved: boolean) => void }) {
  const { organization, environment, mayChange } = useEnvironment();
  const update = useUpdateFlagState(organization.id, environment.key, state.flag_key);
  const [initial] = useState(() => ({
    enabled: state.enabled,
    percentage: String(state.rollout_percentage),
    text: state.sensitive ? "" : formatValue(state.value),
    rules: draftRules(state.rules),
  }));
  const [enabled, setEnabled] = useState(initial.enabled);
  const [percentage, setPercentage] = useState(initial.percentage);
  const [text, setText] = useState(initial.text);
  const [rules, setRules] = useState(initial.rules);
  const [submitted, setSubmitted] = useState(false);

  const type = state.value_type;
  const valueChanged = text !== initial.text;
  const read = readRules(rules);
  const rulesChanged =
    JSON.stringify(read.rules) !== JSON.stringify(readRules(initial.rules).rules);
  const valueProblem = valueChanged ? findProblem(() => parseValue(type, text)) : undefined;
  const percentageProblem = findProblem(() => parsePercentage(percentage));
  const ruleProblems = Object.keys(read.problems).length > 0;
  const changed =
    enabled !== initial.enabled ||
    percentage !== initial.percentage ||
    valueChanged ||
    rulesChanged;

  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (valueProblem || percentageProblem || ruleProblems) return;
    const data: FlagStateUpdate = { expected_revision: state.revision };
    if (enabled !== initial.enabled) data.enabled = enabled;
    if (percentage !== initial.percentage) data.rollout_percentage = parsePercentage(percentage);
    if (valueChanged) data.value = parseValue(type, text);
    if (rulesChanged) data.rules = read.rules;
    onSave(false);
    // Saving replaces this form, after which callbacks passed to `mutate` might not run.
    update.mutateAsync(data).then(
      () => onSave(true),
      () => undefined, // Shown through update.error.
    );
  };
  return (
    <Card title={`In ${environment.name}`}>
      {!mayChange && (
        <Alert kind="info">
          Your role does not allow changing flags in this environment. You can only look.
        </Alert>
      )}
      <form onSubmit={submit}>
        <fieldset disabled={!mayChange || update.isPending} className="space-y-6">
          <Checkbox
            role="switch"
            label="Switched on"
            hint="If off, nobody receives the flag, whatever the settings below."
            checked={enabled}
            onChange={(event) => setEnabled(event.target.checked)}
          />
          {type !== "boolean" && (
            <ValueField
              type={type}
              label="Value when on"
              hint={state.sensitive ? KEEP_HINT : "For users who receive the flag."}
              problem={submitted ? valueProblem : undefined}
              text={text}
              onChange={setText}
            />
          )}
          <div className="max-w-md">
            <Field
              label="Rollout percentage"
              hint="The share of users who receive the flag if no rule below matches them."
              problem={submitted ? percentageProblem : undefined}
            >
              {(props) => (
                <div className="flex items-center gap-3">
                  <input
                    type="range"
                    aria-label="Rollout percentage slider"
                    min={0}
                    max={100}
                    className="flex-1 accent-indigo-700"
                    value={percentageProblem ? 0 : percentage}
                    onChange={(event) => setPercentage(event.target.value)}
                  />
                  <div className="w-20">
                    <input
                      {...props}
                      inputMode="numeric"
                      value={percentage}
                      onChange={(event) => setPercentage(event.target.value)}
                    />
                  </div>
                  %
                </div>
              )}
            </Field>
          </div>
          <div>
            <h3 className="font-medium">Targeting rules</h3>
            <p className="mb-3 text-xs text-slate-600">
              Checked from top to bottom. The first rule that matches a user decides. The attribute{" "}
              <code>user_id</code> targets specific users.
            </p>
            <RulesEditor
              rules={rules}
              problems={submitted ? read.problems : {}}
              onChange={setRules}
            />
          </div>
          {submitted && (valueProblem ?? percentageProblem ?? ruleProblems) && (
            <Alert kind="error">Correct the fields marked in red, then save again.</Alert>
          )}
          <SaveError error={update.error} />
          {mayChange && (
            <Button type="submit" disabled={!changed}>
              {update.isPending ? "Saving…" : `Save changes in ${environment.name}`}
            </Button>
          )}
        </fieldset>
      </form>
    </Card>
  );
}

function DetailsForm({ flag, onSave }: { flag: Flag; onSave: (saved: boolean) => void }) {
  const { organization, may, mayChangeAll } = useEnvironment();
  const update = useUpdateFlag(organization.id, flag.key);
  const initialText = flag.sensitive ? "" : formatValue(flag.default_value);
  const [name, setName] = useState(flag.name);
  const [description, setDescription] = useState(flag.description);
  const [text, setText] = useState(initialText);
  const [submitted, setSubmitted] = useState(false);

  const valueChanged = text !== initialText;
  const problem = valueChanged ? findProblem(() => parseValue(flag.value_type, text)) : undefined;
  const changed = name !== flag.name || description !== flag.description || valueChanged;

  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (problem) return;
    const data: FlagUpdate = { expected_revision: flag.revision };
    if (name !== flag.name) data.name = name;
    if (description !== flag.description) data.description = description;
    if (valueChanged) data.default_value = parseValue(flag.value_type, text);
    onSave(false);
    // Saving replaces this form, after which callbacks passed to `mutate` might not run.
    update.mutateAsync(data).then(
      () => onSave(true),
      () => undefined, // Shown through update.error.
    );
  };
  return (
    <Card title="In all environments">
      <form onSubmit={submit}>
        <fieldset disabled={!may("edit") || update.isPending} className="space-y-4">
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
          {flag.value_type !== "boolean" && (
            <fieldset disabled={!mayChangeAll}>
              <ValueField
                type={flag.value_type}
                label="Value when off"
                hint={flag.sensitive ? KEEP_HINT : "For users who do not receive the flag."}
                problem={submitted ? problem : undefined}
                text={text}
                onChange={setText}
              />
            </fieldset>
          )}
          <SaveError error={update.error} />
          {may("edit") && (
            <Button type="submit" disabled={!changed}>
              Save for all environments
            </Button>
          )}
        </fieldset>
      </form>
    </Card>
  );
}

function ArchiveFlag({ flag }: { flag: Flag }) {
  const { organization, environment } = useEnvironment();
  const navigate = useNavigate();
  const archive = useArchiveFlag(organization.id, flag.key);
  const [open, setOpen] = useState(false);
  const done = () =>
    void navigate(`/organizations/${organization.id}/environments/${environment.key}/flags`);
  return (
    <>
      <Button tone="danger" onClick={() => setOpen(true)}>
        Archive flag
      </Button>
      {open && (
        <ConfirmDialog
          title={`Archive ${flag.key}?`}
          action="Archive in all environments"
          pending={archive.isPending}
          error={archive.error}
          onConfirm={() => archive.mutate(undefined, { onSuccess: done })}
          onClose={() => setOpen(false)}
        >
          <p>
            Applications stop receiving this flag in every environment and use the fallback in their
            code instead.
          </p>
          <p>This cannot be undone, and the key cannot be used again. The history is kept.</p>
        </ConfirmDialog>
      )}
    </>
  );
}

export function FlagPage() {
  const { flagKey = "" } = useParams();
  const { organization, environment, mayChangeAll } = useEnvironment();
  const [saved, setSaved] = useState(false);
  const query = useFlag(organization.id, environment.key, flagKey);
  return (
    <Loaded query={query}>
      {({ flag, state }) => (
        <>
          <PageTitle title={flag.name}>
            {mayChangeAll && !flag.archived_at && <ArchiveFlag flag={flag} />}
          </PageTitle>
          <p className="mb-4 flex flex-wrap items-center gap-2 text-sm">
            <span className="font-mono break-all">{flag.key}</span>
            <Badge color="slate">{VALUE_TYPES[flag.value_type]}</Badge>
            {flag.sensitive && <Badge color="amber">Sensitive</Badge>}
          </p>
          {saved && <Alert kind="success">Saved. Connected applications receive it now.</Alert>}
          {/* A new revision gives a new form, which starts from the new data. */}
          <StateForm key={`state-${state.revision}`} state={state} onSave={setSaved} />
          <DetailsForm key={`flag-${flag.revision}`} flag={flag} onSave={setSaved} />
        </>
      )}
    </Loaded>
  );
}
