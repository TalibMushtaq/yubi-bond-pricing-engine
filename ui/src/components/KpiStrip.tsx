"use client";

import { decimalToPercent, formatFixed, priceClass } from "@/lib/format";
import type { Price } from "@/lib/schemas";

import { ExactValue } from "./ExactValue";

function PriceBadge({ clean, face }: { clean: string; face: string }) {
  const kind = priceClass(clean, face);
  const label = kind === "par" ? "Par" : kind === "discount" ? "Discount" : "Premium";
  return <span className={`badge badge-${kind}`}>{label}</span>;
}

type KpiStripProps = {
  price: Price | null;
  face: string;
  yieldValue: string | null;
  yieldSolved: boolean;
  yieldError: string | null;
  pending: boolean;
};

/** Four headline figures: clean, dirty, accrued and the yield state. */
export function KpiStrip({
  price,
  face,
  yieldValue,
  yieldSolved,
  yieldError,
  pending,
}: KpiStripProps) {
  const status = yieldError !== null ? "Solve failed" : yieldSolved ? "Solved" : "Input";
  const yieldText =
    yieldValue === null ? "—" : `${formatFixed(decimalToPercent(yieldValue), 2)}%`;

  return (
    <div className={`kpi-strip${pending ? " updating" : ""}`} aria-live="polite">
      <div className="kpi">
        <p className="kpi-label">Clean price</p>
        <p className="kpi-value">
          {price === null ? "—" : formatFixed(price.clean_price, 4)}
        </p>
        <div className="kpi-meta">
          {price !== null ? <PriceBadge clean={price.clean_price} face={face} /> : null}
          {price !== null ? (
            <ExactValue value={price.clean_price} label="clean price" />
          ) : null}
        </div>
      </div>

      <div className="kpi">
        <p className="kpi-label">Dirty price</p>
        <p className="kpi-value">
          {price === null ? "—" : formatFixed(price.dirty_price, 4)}
        </p>
        <p className="kpi-sub">Clean plus accrued</p>
      </div>

      <div className="kpi">
        <p className="kpi-label">Accrued interest</p>
        <p className="kpi-value">
          {price === null ? "—" : formatFixed(price.accrued_interest, 4)}
        </p>
        <p className="kpi-sub">{price?.day_count_used ?? "Per 100 face"}</p>
      </div>

      <div className="kpi">
        <p className="kpi-label">Yield</p>
        <p className="kpi-value">{yieldText}</p>
        <p className={`kpi-sub${yieldError !== null ? " kpi-sub-danger" : ""}`}>
          {status}
        </p>
      </div>
    </div>
  );
}
