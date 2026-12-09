"use client";

import { useEffect, useState } from "react";

import { postCurve, toEngineError } from "@/lib/api";
import { compareDecimalText, decimalToPercent, formatFixed } from "@/lib/format";
import type { SelectedBond } from "@/lib/portfolio";
import type { Curve } from "@/lib/schemas";

import { CompareCurves } from "./CompareCurves";
import type { CurveSeries } from "./CompareCurves";
import type { CurveReference } from "./Curve";

const SERIES_COLORS = ["#10B981", "#60A5FA", "#F59E0B", "#A78BFA", "#F472B6"];

type MatrixRow = {
  label: string;
  values: (string | null)[];
  format: (value: string) => string;
  extreme?: "min" | "max" | "both";
};

function extremes(
  values: (string | null)[],
  mode: "min" | "max" | "both",
): Set<string> {
  const present = values.filter((value): value is string => value !== null);
  if (present.length < 2) {
    return new Set();
  }
  let lowest = present[0];
  let highest = present[0];
  for (const value of present) {
    if (compareDecimalText(value, lowest) < 0) {
      lowest = value;
    }
    if (compareDecimalText(value, highest) > 0) {
      highest = value;
    }
  }
  if (mode === "min") {
    return new Set([lowest]);
  }
  if (mode === "max") {
    return new Set([highest]);
  }
  return new Set([lowest, highest]);
}

function percent(value: string): string {
  return `${formatFixed(decimalToPercent(value), 2)}%`;
}

function fixed4(value: string): string {
  return formatFixed(value, 4);
}

type ComparePanelProps = {
  selection: SelectedBond[];
  onRemove: (key: string) => void;
  onClose: () => void;
};

/** Side-by-side matrix plus overlaid price-yield curves for 2 to 5 bonds. */
export function ComparePanel({
  selection,
  onRemove,
  onClose,
}: ComparePanelProps) {
  const [curves, setCurves] = useState<Record<string, Curve>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all(
      selection.map(async (item) => {
        const curve = await postCurve(item.bond, item.settlement, item.yield);
        return [item.key, curve] as const;
      }),
    )
      .then((entries) => {
        if (active) {
          setCurves(Object.fromEntries(entries));
        }
      })
      .catch((caught: unknown) => {
        if (active) {
          setError(toEngineError(caught).message);
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [selection]);

  const rows: MatrixRow[] = [
    {
      label: "Coupon",
      values: selection.map((item) => item.bond.coupon_rate),
      format: percent,
    },
    {
      label: "Maturity",
      values: selection.map((item) => item.bond.maturity_date),
      format: (value) => value,
    },
    {
      label: "Day count",
      values: selection.map((item) => item.bond.day_count),
      format: (value) => value,
    },
    {
      label: "Frequency",
      values: selection.map((item) => String(item.bond.frequency)),
      format: (value) => value,
    },
    {
      label: "Yield",
      values: selection.map((item) => item.yield),
      format: percent,
      extreme: "max",
    },
    {
      label: "Clean price",
      values: selection.map((item) => item.cleanPrice),
      format: fixed4,
      extreme: "min",
    },
    {
      label: "Accrued",
      values: selection.map((item) => item.accrued),
      format: fixed4,
    },
    {
      label: "Dirty price",
      values: selection.map((item) => item.dirtyPrice),
      format: fixed4,
    },
    {
      label: "Modified duration",
      values: selection.map((item) => item.risk.modified_duration),
      format: fixed4,
      extreme: "both",
    },
    {
      label: "Convexity",
      values: selection.map((item) => item.risk.convexity),
      format: fixed4,
    },
    {
      label: "DV01",
      values: selection.map((item) => item.risk.dv01),
      format: fixed4,
    },
  ];

  const series: CurveSeries[] = selection
    .map((item, index) => ({
      key: item.key,
      label: item.label,
      color: SERIES_COLORS[index % SERIES_COLORS.length],
      points: curves[item.key]?.points ?? [],
    }))
    .filter((item) => item.points.length > 0);

  const reference: CurveReference | null = (() => {
    if (selection.length === 0) {
      return null;
    }
    const first = selection[0].bond;
    if (!selection.every((item) => item.bond.redemption === first.redemption)) {
      return null;
    }
    return first.redemption === first.face
      ? { value: first.face, label: `Par ${first.face}` }
      : { value: first.redemption, label: `Redemption ${first.redemption}` };
  })();

  return (
    <section className="compare">
      <div className="compare-head">
        <div>
          <h2 className="panel-title">Compare {selection.length} bonds</h2>
          <p className="panel-sub">
            Highest yield, lowest clean price and shortest / longest duration are marked.
          </p>
        </div>
        <button type="button" className="nav-button" onClick={onClose}>
          Back to portfolio
        </button>
      </div>

      {selection.length < 2 ? (
        <p className="empty">Select at least 2 bonds to compare.</p>
      ) : (
        <>
          {error !== null ? (
            <p className="banner" role="alert">
              {error}
            </p>
          ) : null}

          <div className="table-scroll">
            <table className="data-table compare-matrix">
              <thead>
                <tr>
                  <th scope="col">Metric</th>
                  {selection.map((item, index) => (
                    <th scope="col" key={item.key}>
                      <span
                        className="legend-swatch"
                        style={{
                          backgroundColor: SERIES_COLORS[index % SERIES_COLORS.length],
                        }}
                        aria-hidden="true"
                      />
                      {item.label}
                      <button
                        type="button"
                        className="link-button compare-remove"
                        onClick={() => onRemove(item.key)}
                      >
                        Remove
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const marked = row.extreme
                    ? extremes(row.values, row.extreme)
                    : new Set<string>();
                  return (
                    <tr key={row.label}>
                      <th scope="row">{row.label}</th>
                      {row.values.map((value, index) => (
                        <td
                          key={selection[index].key}
                          className={`mono${
                            value !== null && marked.has(value) ? " best" : ""
                          }`}
                        >
                          {value === null ? "—" : row.format(value)}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="panel compare-curve-panel">
            <h2 className="panel-title">Overlaid price-yield curves</h2>
            {loading && series.length === 0 ? (
              <p className="empty">Loading curves…</p>
            ) : (
              <CompareCurves series={series} reference={reference} />
            )}
          </div>
        </>
      )}
    </section>
  );
}
