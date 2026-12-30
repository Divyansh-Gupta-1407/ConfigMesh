import { useState } from "react";
import { Link, useParams } from "react-router";

import { useRollback, useVersionComparison } from "../api/queries";
import type { DifferenceReason, RollbackResult, Version } from "../api/types";
import { Differences } from "../components/differences";
import {
  Alert,
  Button,
  Card,
  ConfirmDialog,
  Empty,
  Loaded,
  PageTitle,
  linkStyle,
} from "../components/ui";
import { compareSnapshots } from "../logic/differences";
import { CHANGES, formatDate } from "../logic/text";
import { useEnvironment } from "./access";

const REASONS: Record<DifferenceReason, string> = {
  created_later: "was created later, so it is now switched off",
  archived: "is archived and stays archived",
  default_value_changed: "keeps its newer value for users who do not receive it",
};

function RollbackOutcome({ result }: { result: RollbackResult }) {
  return (
    <Alert kind="success">
      <p>
        The settings of version {result.restored_version} are active again, as version{" "}
        {result.version}.
      </p>
      {result.differences.length > 0 && (
        <>
          <p className="mt-2">Some flags still differ from version {result.restored_version}:</p>
          <ul className="list-disc pl-5">
            {result.differences.map(({ flag_key, reason }) => (
              <li key={`${flag_key} ${reason}`}>
                <span className="font-mono">{flag_key}</span> {REASONS[reason]}
              </li>
            ))}
          </ul>
        </>
      )}
    </Alert>
  );
}

function Rollback({ selected, current }: { selected: Version; current: Version }) {
  const { organization, environment } = useEnvironment();
  const rollback = useRollback(organization.id, environment.key);
  const [open, setOpen] = useState(false);
  const start = () => {
    rollback.reset();
    setOpen(true);
  };
  return (
    <>
      {rollback.data && <RollbackOutcome result={rollback.data} />}
      <Button tone="danger" onClick={start}>
        Roll back to version {selected.version}
      </Button>
      {open && (
        <ConfirmDialog
          title={`Roll back ${environment.name} to version ${selected.version}?`}
          action="Roll back"
          pending={rollback.isPending}
          error={rollback.error}
          onConfirm={() =>
            rollback.mutate(
              { version: selected.version, expected_version: current.version },
              { onSuccess: () => setOpen(false) },
            )
          }
          onClose={() => setOpen(false)}
        >
          <p>
            Every flag in {environment.name} gets the settings it had in version {selected.version}.
            Connected applications receive them immediately.
          </p>
          <p>Flags created since then are switched off. Archived flags stay archived.</p>
          <p>The history is kept: this creates a new version, so you can undo it the same way.</p>
        </ConfirmDialog>
      )}
    </>
  );
}

function VersionDetails({ version }: { version: number }) {
  const { organization, environment, may } = useEnvironment();
  return (
    <Loaded query={useVersionComparison(organization.id, environment.key, version)}>
      {({ selected, previous, current }) => (
        <>
          <p className="mb-4 text-sm">
            {CHANGES[selected.change_type]}
            {selected.restored_version !== null &&
              ` to version ${selected.restored_version}`} · {formatDate(selected.created_at)}
          </p>
          <Card title="What this version changed">
            {previous ? (
              <Differences
                differences={compareSnapshots(previous.snapshot, selected.snapshot)}
                labels={["Before", "After"]}
              />
            ) : (
              <p className="text-sm text-slate-600">This is the first version.</p>
            )}
          </Card>
          {selected.version === current.version ? (
            <Alert kind="info">This is the current version.</Alert>
          ) : (
            <Card title={`Compared with the current version (${current.version})`}>
              <Differences
                differences={compareSnapshots(current.snapshot, selected.snapshot)}
                labels={["Now", `In version ${selected.version}`]}
              />
              {may("release") && (
                <div className="mt-4">
                  <Rollback selected={selected} current={current} />
                </div>
              )}
            </Card>
          )}
        </>
      )}
    </Loaded>
  );
}

export function VersionPage() {
  const { version = "" } = useParams();
  if (!/^[1-9]\d{0,8}$/.test(version)) return <Empty title="This version does not exist." />;
  return (
    <>
      <Link to=".." relative="path" className={`text-sm ${linkStyle}`}>
        ← History
      </Link>
      <PageTitle title={`Version ${version}`} />
      <VersionDetails key={version} version={Number(version)} />
    </>
  );
}
