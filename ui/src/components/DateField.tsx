"use client";

import { useEffect, useRef, useState } from "react";

import { formatIsoAsDayMonthYear, parseDayMonthYear } from "@/lib/dates";
import type { HintKey } from "@/lib/hints";

import { Hint } from "./Hint";

type DateFieldProps = {
  id: string;
  label: string;
  value: string;
  onChange: (iso: string) => void;
  hint?: HintKey;
  allowEmpty?: boolean;
};

/**
 * dd/mm/yyyy date field.
 *
 * Native `<input type="date">` renders in the browser's locale, which is
 * mm/dd/yyyy on US machines. The visible field is text so the format is fixed;
 * the hidden native input still provides the calendar picker.
 */
export function DateField({
  id,
  label,
  value,
  onChange,
  hint,
  allowEmpty = false,
}: DateFieldProps) {
  const [text, setText] = useState(() => formatIsoAsDayMonthYear(value));
  const [invalid, setInvalid] = useState(false);
  const nativeRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setText(formatIsoAsDayMonthYear(value));
    setInvalid(false);
  }, [value]);

  function handleText(next: string) {
    setText(next);
    const trimmed = next.trim();
    if (trimmed === "" && allowEmpty) {
      setInvalid(false);
      onChange("");
      return;
    }
    const iso = parseDayMonthYear(trimmed);
    if (iso === null) {
      setInvalid(trimmed.length >= 10);
      return;
    }
    setInvalid(false);
    onChange(iso);
  }

  function handleBlur() {
    if (text.trim() === "" && allowEmpty) {
      setInvalid(false);
      return;
    }
    if (invalid || text.trim() === "") {
      setText(formatIsoAsDayMonthYear(value));
      setInvalid(false);
    }
  }

  function openPicker() {
    const input = nativeRef.current;
    if (input === null) {
      return;
    }
    const picker = input as HTMLInputElement & { showPicker?: () => void };
    if (typeof picker.showPicker === "function") {
      try {
        picker.showPicker();
        return;
      } catch {
        // Fall through to focus/click when the browser refuses.
      }
    }
    input.focus();
    input.click();
  }

  return (
    <div className="form-field">
      <div className="form-label-row">
        <label className="form-label" htmlFor={id}>
          {label}
        </label>
        {hint ? <Hint term={hint} label={label} /> : null}
      </div>
      <div className={`input-wrap date-wrap${invalid ? " input-invalid" : ""}`}>
        <input
          id={id}
          className="input"
          type="text"
          inputMode="numeric"
          placeholder="dd/mm/yyyy"
          value={text}
          autoComplete="off"
          spellCheck={false}
          aria-invalid={invalid || undefined}
          onChange={(event) => handleText(event.target.value)}
          onBlur={handleBlur}
        />
        <button
          type="button"
          className="date-picker-button"
          aria-label={`Choose ${label}`}
          onClick={openPicker}
        >
          <svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true">
            <rect
              x="2"
              y="3"
              width="12"
              height="11"
              rx="1.5"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.2"
            />
            <path
              d="M2 6h12M5 2v3M11 2v3"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.2"
            />
          </svg>
        </button>
        <input
          ref={nativeRef}
          type="date"
          className="date-native"
          tabIndex={-1}
          aria-hidden="true"
          value={value}
          onChange={(event) => {
            if (event.target.value !== "") {
              onChange(event.target.value);
            }
          }}
        />
      </div>
    </div>
  );
}
