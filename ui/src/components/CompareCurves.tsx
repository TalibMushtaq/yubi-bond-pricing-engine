"use client";

import type { PointerEvent } from "react";
import { useMemo, useRef, useState } from "react";

import type { CurveReference } from "./Curve";

const WIDTH = 900;
const HEIGHT = 380;
const PAD = { top: 24, right: 26, bottom: 42, left: 66 };
const DEFAULT_REFERENCE: CurveReference = { value: "100", label: "Par 100" };

export type CurveSeries = {
  key: string;
  label: string;
  color: string;
  points: { yield: string; price: string }[];
};

type Point = { y: number; p: number };

function clamp(value: number, low: number, high: number): number {
  return Math.min(high, Math.max(low, value));
}

function interpolate(points: Point[], target: number): number {
  const first = points[0];
  const last = points[points.length - 1];
  if (target <= first.y) {
    return first.p;
  }
  if (target >= last.y) {
    return last.p;
  }
  for (let index = 0; index < points.length - 1; index += 1) {
    const left = points[index];
    const right = points[index + 1];
    if (target >= left.y && target <= right.y) {
      const ratio = right.y === left.y ? 0 : (target - left.y) / (right.y - left.y);
      return left.p + (right.p - left.p) * ratio;
    }
  }
  return last.p;
}

/** Overlaid price-yield curves on one shared scale with a toggling legend. */
export function CompareCurves({
  series,
  reference = DEFAULT_REFERENCE,
}: {
  series: CurveSeries[];
  reference?: CurveReference | null;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [hoverYield, setHoverYield] = useState<number | null>(null);

  const parsed = useMemo(
    () =>
      series.map((item) => ({
        ...item,
        parsed: item.points.map((point) => ({
          y: Number(point.yield),
          p: Number(point.price),
        })),
      })),
    [series],
  );

  const visible = parsed.filter((item) => !hidden.has(item.key));
  const scaleSet = visible.length > 0 ? visible : parsed;

  if (parsed.length === 0) {
    return <p className="empty">Select bonds to compare their curves.</p>;
  }

  const referenceValue = reference === null ? null : Number(reference.value);
  const allPrices = [
    ...scaleSet.flatMap((item) => item.parsed.map((point) => point.p)),
    ...(referenceValue === null ? [] : [referenceValue]),
  ];
  const allYields = scaleSet.flatMap((item) => item.parsed.map((point) => point.y));
  const minY = Math.min(...allYields);
  const maxY = Math.max(...allYields);
  const minP = Math.min(...allPrices);
  const maxP = Math.max(...allPrices);
  const spanP = maxP - minP || 1;

  const x = (value: number) =>
    PAD.left + ((value - minY) / (maxY - minY || 1)) * (WIDTH - PAD.left - PAD.right);
  const y = (value: number) =>
    PAD.top + (1 - (value - minP) / spanP) * (HEIGHT - PAD.top - PAD.bottom);

  function toggle(key: string) {
    setHidden((previous) => {
      const next = new Set(previous);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });
  }

  function onPointerMove(event: PointerEvent<SVGSVGElement>) {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) {
      return;
    }
    const localX = ((event.clientX - rect.left) / rect.width) * WIDTH;
    const ratio = clamp(
      (localX - PAD.left) / (WIDTH - PAD.left - PAD.right),
      0,
      1,
    );
    setHoverYield(minY + ratio * (maxY - minY));
  }

  const xTicks = [0, 1, 2, 3].map((index) => minY + (index / 3) * (maxY - minY));
  const yTicks = [0, 1, 2, 3].map((index) => minP + (index / 3) * (maxP - minP));

  return (
    <div className="compare-curves">
      <div className="compare-legend" role="group" aria-label="Curve series">
        {series.map((item) => (
          <button
            key={item.key}
            type="button"
            className="legend-item"
            aria-pressed={!hidden.has(item.key)}
            onClick={() => toggle(item.key)}
          >
            <span
              className="legend-swatch"
              style={{ backgroundColor: item.color }}
              aria-hidden="true"
            />
            {item.label}
          </button>
        ))}
      </div>

      <svg
        ref={svgRef}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="curve-svg"
        role="img"
        aria-label="Overlaid price-yield curves"
        onPointerMove={onPointerMove}
        onPointerLeave={() => setHoverYield(null)}
      >
        {yTicks.map((tick) => (
          <g key={`y-${tick}`}>
            <line
              x1={PAD.left}
              x2={WIDTH - PAD.right}
              y1={y(tick)}
              y2={y(tick)}
              className="curve-grid"
            />
            <text x={PAD.left - 10} y={y(tick) + 4} className="curve-tick" textAnchor="end">
              {tick.toFixed(2)}
            </text>
          </g>
        ))}
        {xTicks.map((tick) => (
          <g key={`x-${tick}`}>
            <line
              x1={x(tick)}
              x2={x(tick)}
              y1={PAD.top}
              y2={HEIGHT - PAD.bottom}
              className="curve-grid"
            />
            <text
              x={x(tick)}
              y={HEIGHT - PAD.bottom + 20}
              className="curve-tick"
              textAnchor="middle"
            >
              {(tick * 100).toFixed(2)}%
            </text>
          </g>
        ))}

        {referenceValue !== null && reference !== null ? (
          <>
            <line
              x1={PAD.left}
              x2={WIDTH - PAD.right}
              y1={y(referenceValue)}
              y2={y(referenceValue)}
              className="curve-par-line"
            />
            <text
              x={WIDTH - PAD.right}
              y={y(referenceValue) - 6}
              className="curve-par-label"
              textAnchor="end"
            >
              {reference.label}
            </text>
          </>
        ) : null}

        {visible.map((item) => (
          <path
            key={item.key}
            d={item.parsed
              .map(
                (point, index) =>
                  `${index === 0 ? "M" : "L"}${x(point.y)},${y(point.p)}`,
              )
              .join(" ")}
            className="curve-line"
            style={{ stroke: item.color }}
          />
        ))}

        {hoverYield !== null ? (
          <>
            <line
              x1={x(hoverYield)}
              x2={x(hoverYield)}
              y1={PAD.top}
              y2={HEIGHT - PAD.bottom}
              className="curve-crosshair"
            />
            {visible.map((item) => {
              const price = interpolate(item.parsed, hoverYield);
              return (
                <circle
                  key={item.key}
                  cx={x(hoverYield)}
                  cy={y(price)}
                  r={4}
                  style={{ fill: item.color }}
                />
              );
            })}
          </>
        ) : null}
      </svg>

      {hoverYield !== null ? (
        <div className="compare-readout" aria-live="polite">
          <p className="compare-readout-yield">{(hoverYield * 100).toFixed(2)}%</p>
          {visible.map((item) => (
            <p key={item.key} className="compare-readout-row">
              <span
                className="legend-swatch"
                style={{ backgroundColor: item.color }}
                aria-hidden="true"
              />
              <span className="compare-readout-label">{item.label}</span>
              <span className="mono">
                {interpolate(item.parsed, hoverYield).toFixed(4)}
              </span>
            </p>
          ))}
        </div>
      ) : (
        <p className="curve-caption">
          Hover the chart to read every curve at the same yield.
        </p>
      )}
    </div>
  );
}
