"use client";

import { MODES } from "@/lib/urlState";
import type { Mode } from "@/lib/urlState";

/** Segmented control for the five workbench modes. */
export function ModeSwitch({
  mode,
  onChange,
}: {
  mode: Mode;
  onChange: (mode: Mode) => void;
}) {
  return (
    <div className="mode-switch" role="group" aria-label="Workbench mode">
      {MODES.map((item) => (
        <button
          key={item.value}
          type="button"
          className="mode-button"
          aria-pressed={mode === item.value}
          onClick={() => onChange(item.value)}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}
