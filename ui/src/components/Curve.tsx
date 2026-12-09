"use client";

import type { KeyboardEvent, PointerEvent } from "react";
import { useMemo, useRef, useState } from "react";

import type { Curve as CurveData } from "@/lib/schemas";

const WIDTH = 760;
const HEIGHT = 340;
const PAD = { top: 24, right: 26, bottom: 42, left: 66 };
const KEY_STEP = 0.0001;

type Point = { y: number; p: number };

export type CurveReference = { value: string; label: string };

const DEFAULT_REFERENCE: CurveReference = { value: "100", label: "Par 100" };

type Props = {
  curve: CurveData;
  large?: boolean;
  reference?: CurveReference;
  onCommit: (yieldDecimal: string) => void;
};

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
 * converted to floats only for pixel projection and drag previews; a committed
 * value always goes back through the API as an exact decimal string.
 */
export function Curve({
  curve,
  large = false,
  reference = DEFAULT_REFERENCE,
  onCommit,
}: Props) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [preview, setPreview] = useState<Point | null>(null);
  const [hover, setHover] = useState<Point | null>(null);
  const [dragging, setDragging] = useState(false);

  const points = useMemo(
    () => curve.points.map((point) => ({ y: Number(point.yield), p: Number(point.price) })),
    [curve.points],
  );
  const minY = points[0].y;
  const maxY = points[points.length - 1].y;
  const prices = points.map((point) => point.p);
  const referenceValue = Number(reference.value);
  const minP = Math.min(...prices, referenceValue);
  const maxP = Math.max(...prices, referenceValue);
  const spanP = maxP - minP || 1;

  const x = (value: number) =>
    PAD.left + ((value - minY) / (maxY - minY || 1)) * (WIDTH - PAD.left - PAD.right);
  const y = (value: number) =>
    PAD.top + (1 - (value - minP) / spanP) * (HEIGHT - PAD.top - PAD.bottom);

  const anchor: Point = {
    y: Number(curve.anchor.yield),
    p: Number(curve.anchor.price),
  };
  const handlePoint = preview ?? anchor;
  const readPoint = preview ?? hover ?? anchor;
  const approximate = preview !== null;

  function pointFromClientX(clientX: number): Point | null {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) {
      return null;
    }
    const localX = ((clientX - rect.left) / rect.width) * WIDTH;
    const ratio = clamp(
      (localX - PAD.left) / (WIDTH - PAD.left - PAD.right),
      0,
      1,
    );
    const target = minY + ratio * (maxY - minY);
    return { y: target, p: interpolate(points, target) };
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
    const point = pointFromClientX(event.clientX);
    if (point !== null) {
      setPreview(point);
    }
  }

  function onPointerMove(event: PointerEvent<SVGElement>) {
    const point = pointFromClientX(event.clientX);
    if (point === null) {
      return;
    }
    if (dragging) {
      setPreview(point);
    } else {
      setHover(point);
    }
  }

  function onPointerLeave() {
    if (!dragging) {
      setHover(null);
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
        onPointerLeave={onPointerLeave}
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
          x1={x(readPoint.y)}
          x2={x(readPoint.y)}
          y1={PAD.top}
          y2={HEIGHT - PAD.bottom}
          className="curve-crosshair"
        />
        <line
          x1={PAD.left}
          x2={WIDTH - PAD.right}
          y1={y(readPoint.p)}
          y2={y(readPoint.p)}
          className="curve-crosshair"
        />
        <circle cx={x(handlePoint.y)} cy={y(handlePoint.p)} r={5} className="curve-handle" />

        <text
          data-testid="curve-readout"
          x={clamp(x(readPoint.y) + 12, PAD.left, WIDTH - PAD.right - 160)}
          y={clamp(y(readPoint.p) - 14, PAD.top + 14, HEIGHT - PAD.bottom - 8)}
          className="curve-readout"
        >
          {approximate ? "≈ " : ""}
          {(readPoint.y * 100).toFixed(2)}% · {readPoint.p.toFixed(4)}
        </text>

        <circle
          cx={x(handlePoint.y)}
          cy={y(handlePoint.p)}
          r={22}
          className="curve-focus"
          role="slider"
          tabIndex={0}
          aria-label="Yield handle"
          aria-valuemin={minY}
          aria-valuemax={maxY}
          aria-valuenow={Number(handlePoint.y.toFixed(6))}
          aria-valuetext={`${(handlePoint.y * 100).toFixed(2)} percent yield, price ${handlePoint.p.toFixed(4)}`}
          onKeyDown={onKeyDown}
          onKeyUp={onKeyUp}
        />
      </svg>
    </figure>
  );
}
