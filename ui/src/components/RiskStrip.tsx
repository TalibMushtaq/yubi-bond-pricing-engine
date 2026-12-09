"use client";

import { formatFixed } from "@/lib/format";
import {
  convexityCue,
  dv01Cue,
  macaulayDurationCue,
  modifiedDurationCue,
  yieldElasticityCue,
} from "@/lib/riskCues";
import type { RiskCue } from "@/lib/riskCues";
import type { Risk } from "@/lib/schemas";

import { RiskPill } from "./RiskPill";

type Item = {
  label: string;
  value: string | undefined;
  cue: RiskCue;
  unit: string;
  reversed: boolean;
};

/** Five compact risk measures with semantic tiers and a continuous gauge. */
export function RiskStrip({ risk, face }: { risk: Risk | null; face: string }) {
  const items: Item[] = [
    {
      label: "Macaulay",
      value: risk?.macaulay_duration,
      cue: macaulayDurationCue(risk?.macaulay_duration),
      unit: "yr",
      reversed: false,
    },
    {
      label: "Modified",
      value: risk?.modified_duration,
      cue: modifiedDurationCue(risk?.modified_duration),
      unit: "",
      reversed: false,
    },
    {
      label: "Convexity",
      value: risk?.convexity,
      cue: convexityCue(risk?.convexity),
      unit: "",
      reversed: true,
    },
    {
      label: "DV01",
      value: risk?.dv01,
      cue: dv01Cue(risk?.dv01, face),
      unit: "",
      reversed: false,
    },
    {
      label: "Elasticity",
      value: risk?.yield_elasticity,
      cue: yieldElasticityCue(risk?.yield_elasticity),
      unit: "",
      reversed: false,
    },
  ];

  return (
    <div className="risk-strip-wrap">
      <div className="risk-strip" aria-label="Risk measures">
        {items.map((item) => (
          <div
            key={item.label}
            className={`risk-item risk-${item.cue.tone}${
              item.reversed ? " risk-reversed" : ""
            }`}
          >
            <div className="risk-head">
              <p className="risk-label">{item.label}</p>
              <RiskPill cue={item.cue} />
            </div>
            <p className="risk-value">
              {item.value === undefined ? "—" : formatFixed(item.value, 4)}
              {item.value !== undefined && item.unit !== "" ? (
                <span className="risk-unit"> {item.unit}</span>
              ) : null}
            </p>
            <div className="risk-bar" aria-hidden="true">
              <div className="risk-bar-track" />
              <div
                className="risk-bar-fill"
                style={{ width: `${item.cue.positionPct}%` }}
              />
              <div
                className="risk-bar-marker"
                style={{ left: `${item.cue.positionPct}%` }}
              />
            </div>
          </div>
        ))}
      </div>
      <p className="risk-legend">
        Color indicates rate sensitivity (green = lower, red = higher); convexity is
        favorable when higher.
      </p>
    </div>
  );
}
