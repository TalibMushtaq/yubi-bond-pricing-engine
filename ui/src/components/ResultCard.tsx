"use client";

import type { ReactNode } from "react";

import { decimalToPercent, formatDisplay } from "@/lib/format";
import type { Price, Risk, YieldResult } from "@/lib/schemas";
import type { Mode } from "@/lib/urlState";

type ResultCardProps = {
  mode: Mode;
  price: Price | null;
  yieldResult: YieldResult | null;
  risk: Risk | null;
  pending: boolean;
  stale: boolean;
};

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

/** The promoted right-hand result: one headline numeral plus supporting figures. */
export function ResultCard({
  mode,
  price,
  yieldResult,
  risk,
  pending,
  stale,
}: ResultCardProps) {
  let body: ReactNode;

  if (mode === "price" && price !== null) {
    body = (
      <>
        <p className="headline-label">Clean price per 100 face</p>
        <p className="headline-value">{formatDisplay(price.clean_price)}</p>
        <dl className="stat-list">
          <Stat label="Accrued interest" value={formatDisplay(price.accrued_interest)} />
          <Stat label="Dirty price" value={formatDisplay(price.dirty_price)} />
          <Stat label="Day count" value={price.day_count_used} />
          <Stat label="Compounding" value={`${price.compounding}× per year`} />
        </dl>
      </>
    );
  } else if (mode === "yield" && yieldResult !== null) {
    body = (
      <>
        <p className="headline-label">Yield to maturity</p>
        <p className="headline-value">
          {formatDisplay(decimalToPercent(yieldResult.yield))}%
        </p>
        <dl className="stat-list">
          <Stat label="Clean price" value={formatDisplay(yieldResult.clean_price)} />
          <Stat label="Day count" value={yieldResult.day_count_used} />
          <Stat label="Settlement" value={yieldResult.settlement} />
        </dl>
      </>
    );
  } else if (mode === "risk" && risk !== null) {
    body = (
      <>
        <p className="headline-label">Risk per 100 face</p>
        <dl className="risk-grid">
          <Stat
            label="Macaulay duration"
            value={`${formatDisplay(risk.macaulay_duration)} yr`}
          />
          <Stat
            label="Modified duration"
            value={formatDisplay(risk.modified_duration)}
          />
          <Stat label="Convexity" value={formatDisplay(risk.convexity)} />
          <Stat label="DV01" value={formatDisplay(risk.dv01)} />
        </dl>
        <p className="stat-muted">
          Yield elasticity {formatDisplay(risk.yield_elasticity)} ·{" "}
          {risk.day_count_used}
        </p>
      </>
    );
  } else {
    body = <p className="empty">Describe a bond to see its price.</p>;
  }

  return (
    <section
      className={`card${pending ? " updating" : ""}`}
      aria-live="polite"
      aria-busy={pending}
    >
      <div className="card-top" aria-hidden="true" />
      {body}
      {stale ? <p className="stale-note">Out of date</p> : null}
    </section>
  );
}
