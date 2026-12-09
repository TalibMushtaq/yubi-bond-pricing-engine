"use client";

import type { KeyboardEvent, PointerEvent } from "react";
import { useMemo, useRef, useState } from "react";

import type { Curve as CurveData } from "@/lib/schemas";

const WIDTH = 680;
const HEIGHT = 280;
const PAD = { top: 18, right: 22, bottom: 36, left: 64 };
const KEY_STEP = 0.0001;

type Props = {
  curve: CurveData;
  large?: boolean;
  onCommit: (yieldDecimal: string) => void;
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

/**
 * Hand-drawn SVG price-yield curve.
 *
 * The engine supplies every exact point, the anchor and the tangent. Numbers are
 * converted to floats only here, for pixel projection and drag previews; a
 * committed value always goes back through the API as an exact decimal string.
 */
export function Curve({ curve, large = false, onCommit }: Props) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [preview, setPreview] = useState<Point | null>(null);
  const [dragging, setDragging] = useState(false);

  const points = useMemo(
    () => curve.points.map((point) => ({ y: Number(point.yield), p: Number(point.price) })),
    [curve.points],
  );
  const minY = points[0].y;
  const maxY = points[points.length - 1].y;
  const prices = points.map((point) => point.p);
  const minP = Math.min(...prices);
  const maxP = Math.max(...prices);
  const spanP = maxP - minP || 1;

  const x = (value: number) =>
    PAD.left + ((value - minY) / (maxY - minY || 1)) * (WIDTH - PAD.left - PAD.right);
  const y = (value: number) =>
    PAD.top + (1 - (value - minP) / spanP) * (HEIGHT - PAD.top - PAD.bottom);

  const anchor: Point = {
    y: Number(curve.anchor.yield),
    p: Number(curve.anchor.price),
  };
  const shown = preview ?? anchor;
  const approximate = preview !== null;

  function setFromClientX(clientX: number) {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) {
      return;
    }
    const localX = ((clientX - rect.left) / rect.width) * WIDTH;
    const ratio = clamp(
      (localX - PAD.left) / (WIDTH - PAD.left - PAD.right),
      0,
      1,
    );
    const target = minY + ratio * (maxY - minY);
    setPreview({ y: target, p: interpolate(points, target) });
  }

  function commit() {
    if (preview !== null) {
      onCommit(preview.y.toFixed(6));
      setPreview(null);
    }
    setDragging(false);
  }

  function onPointerDown(event: PointerEvent<SVGElement>) {
    event.currentTarget.setPointerCapture?.(event.pointerId);
    setDragging(true);
    setFromClientX(event.clientX);
  }

  function onPointerMove(event: PointerEvent<SVGElement>) {
    if (dragging) {
      setFromClientX(event.clientX);
    }
  }

  function onKeyDown(event: KeyboardEvent<SVGCircleElement>) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") {
      return;
    }
    event.preventDefault();
    const current = preview?.y ?? anchor.y;
    const next = clamp(
      current + (event.key === "ArrowRight" ? KEY_STEP : -KEY_STEP),
      minY,
      maxY,
    );
    setPreview({ y: next, p: interpolate(points, next) });
  }

  function onKeyUp(event: KeyboardEvent<SVGCircleElement>) {
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      commit();
    }
  }

  const path = points
    .map((point, index) => `${index === 0 ? "M" : "L"}${x(point.y)},${y(point.p)}`)
    .join(" ");

  const xTicks = [0, 1, 2, 3].map((index) => minY + (index / 3) * (maxY - minY));
  const yTicks = [0, 1, 2, 3].map((index) => minP + (index / 3) * (maxP - minP));

  const tangent = curve.tangent;
  const parYield = curve.par_yield === null ? null : Number(curve.par_yield);
  const parPrice = parYield === null ? null : interpolate(points, parYield);

  return (
    <figure className={`curve${large ? " curve-large" : ""}`}>
      <figcaption className="curve-caption">
        Price against yield. Drag the handle or use the arrow keys.
      </figcaption>
      <svg
        ref={svgRef}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="curve-svg"
        role="img"
        aria-label="Price-yield curve"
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
            <text x={PAD.left - 8} y={y(tick) + 4} className="curve-tick" textAnchor="end">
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
              y={HEIGHT - PAD.bottom + 18}
              className="curve-tick"
              textAnchor="middle"
            >
              {(tick * 100).toFixed(2)}%
            </text>
          </g>
        ))}

        <line
          x1={x(Number(tangent.yield_start))}
          y1={y(Number(tangent.price_start))}
          x2={x(Number(tangent.yield_end))}
          y2={y(Number(tangent.price_end))}
          className="curve-tangent"
        />

        <path d={path} className="curve-line" />

        {parYield !== null && parPrice !== null ? (
          <circle cx={x(parYield)} cy={y(parPrice)} r={3} className="curve-par" />
        ) : null}

        <rect
          x={PAD.left}
          y={PAD.top}
          width={WIDTH - PAD.left - PAD.right}
          height={HEIGHT - PAD.top - PAD.bottom}
          className="curve-hit"
          aria-hidden="true"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={commit}
          onPointerCancel={commit}
        />

        <line
          x1={x(shown.y)}
          x2={x(shown.y)}
          y1={PAD.top}
          y2={HEIGHT - PAD.bottom}
          className="curve-guide"
        />
        <circle cx={x(shown.y)} cy={y(shown.p)} r={5} className="curve-handle" />

        <text
          data-testid="curve-readout"
          x={clamp(x(shown.y) + 10, PAD.left, WIDTH - PAD.right - 150)}
          y={clamp(y(shown.p) - 12, PAD.top + 12, HEIGHT - PAD.bottom - 8)}
          className="curve-readout"
        >
          {approximate ? "≈ " : ""}
          {(shown.y * 100).toFixed(2)}% · {shown.p.toFixed(4)}
        </text>

        <circle
          cx={x(shown.y)}
          cy={y(shown.p)}
          r={22}
          className="curve-hit"
          role="slider"
          tabIndex={0}
          aria-label="Yield handle"
          aria-valuemin={minY}
          aria-valuemax={maxY}
          aria-valuenow={Number(shown.y.toFixed(6))}
          aria-valuetext={`${(shown.y * 100).toFixed(2)} percent yield, price ${shown.p.toFixed(4)}`}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={commit}
          onPointerCancel={commit}
          onKeyDown={onKeyDown}
          onKeyUp={onKeyUp}
        />
      </svg>
    </figure>
  );
}
