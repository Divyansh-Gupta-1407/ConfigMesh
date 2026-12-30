/** Small building blocks shared by all pages. */
import type { UseQueryResult } from "@tanstack/react-query";
import { useEffect, useId, useRef, type ComponentProps, type ReactNode } from "react";

type Tone = "primary" | "secondary" | "danger";
const TONES: Record<Tone, string> = {
  primary: "bg-indigo-700 text-white hover:bg-indigo-800",
  secondary: "border border-slate-300 bg-white text-slate-800 hover:bg-slate-100",
  danger: "bg-red-700 text-white hover:bg-red-800",
};
const FOCUS =
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600";
export const buttonStyle = (tone: Tone = "primary") =>
  `inline-flex items-center justify-center rounded-md px-3 py-1.5 text-sm font-medium ${FOCUS} disabled:cursor-not-allowed disabled:opacity-50 ${TONES[tone]}`;
export const inputStyle = `w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm ${FOCUS} aria-invalid:border-red-600 disabled:bg-slate-100 disabled:text-slate-500`;
export const linkStyle = `rounded text-indigo-700 underline-offset-2 hover:underline ${FOCUS}`;

export function Button({
  tone,
  type = "button",
  ...props
}: Omit<ComponentProps<"button">, "className"> & { tone?: Tone }) {
  return <button type={type} className={buttonStyle(tone)} {...props} />;
}

/** The title at the top of a page, which is also the browser tab's title. */
export function PageTitle({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
      <title>{`${title} · ConfigMesh`}</title>
      <h1 className="text-2xl font-semibold break-all">{title}</h1>
      <div className="flex flex-wrap gap-2">{children}</div>
    </div>
  );
}

export function Card({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section className="mb-6 rounded-lg border border-slate-200 bg-white p-5">
      {title && <h2 className="mb-4 text-lg font-semibold">{title}</h2>}
      {children}
    </section>
  );
}

const ALERTS = {
  error: "border-red-300 bg-red-50 text-red-900",
  warning: "border-amber-300 bg-amber-50 text-amber-900",
  success: "border-green-300 bg-green-50 text-green-900",
  info: "border-slate-300 bg-slate-100 text-slate-800",
};

export function Alert({ kind, children }: { kind: keyof typeof ALERTS; children: ReactNode }) {
  return (
    <div
      role={kind === "error" ? "alert" : "status"}
      className={`my-4 rounded-md border px-4 py-3 text-sm whitespace-pre-line ${ALERTS[kind]}`}
    >
      {children}
    </div>
  );
}

export function ErrorAlert({ error }: { error: Error | null }) {
  return error && <Alert kind="error">{error.message}</Alert>;
}

export function Loading() {
  return (
    <p role="status" className="py-10 text-center text-slate-500">
      Loading…
    </p>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-slate-300 bg-white px-6 py-10 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="mt-2 text-sm text-slate-600">{children}</div>}
    </div>
  );
}

/** Show data once it is loaded; until then, that it is loading or what went wrong. */
export function Loaded<Data>({
  query,
  children,
}: {
  query: UseQueryResult<Data>;
  children: (data: Data) => ReactNode;
}) {
  const problem = query.error && (
    <Alert kind="error">
      <p>{query.error.message}</p>
      {query.data !== undefined && <p>What you see below may be out of date.</p>}
      <button className="mt-1 font-medium underline" onClick={() => void query.refetch()}>
        Try again
      </button>
    </Alert>
  );
  if (query.data === undefined) return problem ?? <Loading />;
  return (
    <>
      {problem}
      {children(query.data)}
    </>
  );
}

const BADGES = {
  green: "bg-green-100 text-green-900",
  amber: "bg-amber-100 text-amber-900",
  slate: "bg-slate-200 text-slate-800",
};

export function Badge({ color, children }: { color: keyof typeof BADGES; children: ReactNode }) {
  return (
    <span
      className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${BADGES[color]}`}
    >
      {children}
    </span>
  );
}

/** A label with its input, an optional hint, and the problem with what was entered. */
export function Field({
  label,
  hint,
  problem,
  children,
}: {
  label: string;
  hint?: ReactNode;
  problem?: string | undefined;
  children: (props: {
    id: string;
    className: string;
    "aria-invalid": boolean;
    "aria-describedby": string;
  }) => ReactNode;
}) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-sm font-medium">
        {label}
      </label>
      {children({
        id,
        className: inputStyle,
        "aria-invalid": problem !== undefined,
        "aria-describedby": `${id}-help`,
      })}
      <div id={`${id}-help`} className="mt-1 text-xs">
        {problem ? (
          <p className="text-red-700">{problem}</p>
        ) : (
          hint && <p className="text-slate-600">{hint}</p>
        )}
      </div>
    </div>
  );
}

export function Checkbox({
  label,
  hint,
  ...props
}: Omit<ComponentProps<"input">, "type" | "className"> & { label: string; hint?: string }) {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" className="mt-1 size-4 accent-indigo-700" {...props} />
      <span>
        <span className="font-medium">{label}</span>
        {hint && <span className="block text-xs text-slate-600">{hint}</span>}
      </span>
    </label>
  );
}

export function Table({ columns, children }: { columns: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm [&_td]:px-4 [&_td]:py-3 [&_td]:align-top [&_tbody_tr]:border-t [&_tbody_tr]:border-slate-200">
        <thead className="bg-slate-100 text-slate-700">
          <tr>
            {columns.map((column) => (
              <th key={column} scope="col" className="px-4 py-2 font-medium">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Pager({
  offset,
  limit,
  total,
  onChange,
}: {
  offset: number;
  limit: number;
  total: number;
  onChange: (offset: number) => void;
}) {
  if (total <= limit && offset === 0) return null;
  return (
    <nav aria-label="Pages" className="mt-4 flex items-center justify-between text-sm">
      <Button
        tone="secondary"
        disabled={offset === 0}
        onClick={() => onChange(Math.max(0, offset - limit))}
      >
        Newer
      </Button>
      <span>
        {Math.min(offset + 1, total)}–{Math.min(offset + limit, total)} of {total}
      </span>
      <Button
        tone="secondary"
        disabled={offset + limit >= total}
        onClick={() => onChange(offset + limit)}
      >
        Older
      </Button>
    </nav>
  );
}

/** Ask before doing something with a large effect. Shown while it is rendered. */
export function ConfirmDialog({
  title,
  action,
  pending,
  error,
  onConfirm,
  onClose,
  children,
}: {
  title: string;
  action: string;
  pending: boolean;
  error: Error | null;
  onConfirm: () => void;
  onClose: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => dialog.current?.showModal(), []);
  return (
    <dialog
      ref={dialog}
      aria-labelledby={titleId}
      onClose={onClose}
      className="m-auto w-full max-w-lg rounded-lg p-6 shadow-xl backdrop:bg-slate-900/50"
    >
      <h2 id={titleId} className="text-lg font-semibold">
        {title}
      </h2>
      <div className="mt-3 space-y-2 text-sm text-slate-700">{children}</div>
      <ErrorAlert error={error} />
      <div className="mt-6 flex justify-end gap-2">
        <Button tone="secondary" onClick={onClose}>
          Cancel
        </Button>
        <Button tone="danger" disabled={pending} onClick={onConfirm}>
          {pending ? "Please wait…" : action}
        </Button>
      </div>
    </dialog>
  );
}
