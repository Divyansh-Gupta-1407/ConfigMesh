/** Conversion between flag values and the text in a form. */
import type { ValueType } from "../api/types";

export const VALUE_TYPES: Record<ValueType, string> = {
  boolean: "On/off (boolean)",
  string: "Text",
  number: "Number",
  json: "JSON",
};

/** A problem to show next to the field that caused it. */
export class InputError extends Error {}

export function parseNumber(text: string): number {
  const number = Number(text);
  if (text.trim() === "" || Number.isNaN(number)) throw new InputError("Enter a number.");
  if (Math.abs(number) > Number.MAX_SAFE_INTEGER) throw new InputError("This number is too large.");
  return number;
}

export function parsePercentage(text: string): number {
  if (!/^\d{1,3}$/.test(text) || Number(text) > 100)
    throw new InputError("Enter a whole number from 0 to 100.");
  return Number(text);
}

export function parseValue(type: ValueType, text: string): unknown {
  switch (type) {
    case "boolean":
      return text === "true";
    case "string":
      return text;
    case "number":
      return parseNumber(text);
    case "json": {
      let value: unknown;
      try {
        value = JSON.parse(text);
      } catch {
        throw new InputError("This is not valid JSON.");
      }
      if (value === null || typeof value !== "object")
        throw new InputError("Enter a JSON object {…} or array […].");
      return value;
    }
  }
}

export function formatValue(value: unknown): string {
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

const KEY = /^[a-z][a-z0-9_-]*$/;

export function checkKey(key: string): void {
  if (key.length > 100 || !KEY.test(key)) {
    throw new InputError(
      "Use up to 100 lowercase letters, digits, - and _. The first must be a letter.",
    );
  }
}

/** Return the message of an InputError, or undefined if there was no problem. */
export function findProblem(check: () => unknown): string | undefined {
  try {
    check();
  } catch (error) {
    if (error instanceof InputError) return error.message;
    throw error;
  }
  return undefined;
}
