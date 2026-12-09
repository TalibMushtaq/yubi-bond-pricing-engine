"use client";

import type { HintKey } from "@/lib/hints";

import { Hint } from "./Hint";

type FieldProps = {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: "text" | "date";
  suffix?: string;
  hint?: HintKey;
  placeholder?: string;
  inputMode?: "text" | "decimal" | "numeric";
};

/** One inline, content-sized input with a visually hidden but complete label. */
export function Field({
  id,
  label,
  value,
  onChange,
  type = "text",
  suffix,
  hint,
  placeholder,
  inputMode,
}: FieldProps) {
  return (
    <span className="field">
      <label className="sr-only" htmlFor={id}>
        {label}
      </label>
      <input
        id={id}
        className="field-input"
        type={type}
        value={value}
        placeholder={placeholder}
        inputMode={inputMode}
        autoComplete="off"
        spellCheck={false}
        onChange={(event) => onChange(event.target.value)}
        size={Math.max(value.length, 1)}
      />
      {suffix ? (
        <span className="field-suffix" aria-hidden="true">
          {suffix}
        </span>
      ) : null}
      {hint ? <Hint term={hint} label={label} /> : null}
    </span>
  );
}

type SelectFieldProps = {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string }[];
  hint?: HintKey;
};

/** A native select styled to sit inside the sentence. */
export function SelectField({
  id,
  label,
  value,
  onChange,
  options,
  hint,
}: SelectFieldProps) {
  return (
    <span className="field">
      <label className="sr-only" htmlFor={id}>
        {label}
      </label>
      <select
        id={id}
        className="field-select"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      {hint ? <Hint term={hint} label={label} /> : null}
    </span>
  );
}
