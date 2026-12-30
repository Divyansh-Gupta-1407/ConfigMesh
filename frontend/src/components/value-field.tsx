import type { ValueType } from "../api/types";
import { Field } from "./ui";

/** An input that suits a flag's type. Boolean flags need none: on is true and off is false. */
export function ValueField({
  type,
  label,
  hint,
  problem,
  text,
  onChange,
}: {
  type: ValueType;
  label: string;
  hint: string;
  problem: string | undefined;
  text: string;
  onChange: (text: string) => void;
}) {
  return (
    <Field label={label} hint={hint} problem={problem}>
      {(props) =>
        type === "number" ? (
          <input
            {...props}
            inputMode="decimal"
            value={text}
            onChange={(event) => onChange(event.target.value)}
          />
        ) : (
          <textarea
            {...props}
            rows={type === "json" ? 6 : 2}
            spellCheck={false}
            className={`${props.className} font-mono`}
            value={text}
            onChange={(event) => onChange(event.target.value)}
          />
        )
      }
    </Field>
  );
}
