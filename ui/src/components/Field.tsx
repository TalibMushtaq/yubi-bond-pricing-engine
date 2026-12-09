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
  disabled?: boolean;
};

/** A labelled, block-level text input. */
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
  disabled,
}: FieldProps) {
  return (
    <div className="form-field">
      <div className="form-label-row">
        <label className="form-label" htmlFor={id}>
          {label}
        </label>
        {hint ? <Hint term={hint} label={label} /> : null}
      </div>
      <div className="input-wrap">
        <input
          id={id}
          className="input"
          type={type}
          value={value}
          placeholder={placeholder}
          inputMode={inputMode}
          disabled={disabled}
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => onChange(event.target.value)}
        />
        {suffix ? (
          <span className="input-suffix" aria-hidden="true">
            {suffix}
          </span>
        ) : null}
      </div>
    </div>
  );
}

type SelectFieldProps = {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string }[];
  hint?: HintKey;
  disabled?: boolean;
};

/** A labelled, block-level native select. */
export function SelectField({
  id,
  label,
  value,
  onChange,
  options,
  hint,
  disabled,
}: SelectFieldProps) {
  return (
    <div className="form-field">
      <div className="form-label-row">
        <label className="form-label" htmlFor={id}>
          {label}
        </label>
        {hint ? <Hint term={hint} label={label} /> : null}
      </div>
      <select
        id={id}
        className="select"
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </div>
  );
}
