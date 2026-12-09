"use client";

import { formatFixed } from "@/lib/format";
import type { Risk } from "@/lib/schemas";

/** Five compact risk measures, always fetched alongside the price. */
export function RiskStrip({ risk }: { risk: Risk | null }) {
  const items: { label: string; value: string | undefined; unit: string }[] = [
    { label: "Macaulay", value: risk?.macaulay_duration, unit: "yr" },
    { label: "Modified", value: risk?.modified_duration, unit: "" },
    { label: "Convexity", value: risk?.convexity, unit: "" },
    { label: "DV01", value: risk?.dv01, unit: "" },
    { label: "Elasticity", value: risk?.yield_elasticity, unit: "" },
  ];

  return (
    <div className="risk-strip" aria-label="Risk measures">
      {items.map((item) => (
        <div className="risk-item" key={item.label}>
          <p className="risk-label">{item.label}</p>
          <p className="risk-value">
            {item.value === undefined ? "—" : formatFixed(item.value, 4)}
            {item.value !== undefined && item.unit !== "" ? (
              <span className="risk-unit"> {item.unit}</span>
            ) : null}
          </p>
        </div>
      ))}
    </div>
  );
}
