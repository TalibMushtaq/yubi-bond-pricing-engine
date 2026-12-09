"use client";

import type { RiskCue } from "@/lib/riskCues";

/** Compact semantic pill; the explanation is exposed as a native tooltip. */
export function RiskPill({ cue, dot = false }: { cue: RiskCue; dot?: boolean }) {
  if (cue.label === "—") {
    return null;
  }
  return (
    <span className={`risk-pill risk-${cue.tone}`} title={cue.explanation}>
      {dot ? <span className="risk-dot" aria-hidden="true" /> : null}
      {cue.label}
    </span>
  );
}
