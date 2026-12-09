"use client";

import type { Conventions } from "@/lib/schemas";
import type { FormState, Mode } from "@/lib/urlState";

import { Field, SelectField } from "./Field";

const DAY_COUNT_LABELS: Record<string, string> = {
  THIRTY_360_US: "30/360 US",
  THIRTY_E_360: "30E/360",
  ACT_360: "ACT/360",
  ACT_365F: "ACT/365F",
  ACT_ACT_ICMA: "ACT/ACT ICMA",
  ACT_ACT_ISDA: "ACT/ACT ISDA",
  ACT_ACT_SEBI: "ACT/ACT SEBI",
};

const BDC_LABELS: Record<string, string> = {
  UNADJUSTED: "unadjusted",
  FOLLOWING: "following",
  MODIFIED_FOLLOWING: "modified following",
  PRECEDING: "preceding",
};

const FALLBACK_FREQUENCIES = [
  { value: 0, label: "none" },
  { value: 1, label: "yearly" },
  { value: 2, label: "half-yearly" },
  { value: 4, label: "quarterly" },
  { value: 12, label: "monthly" },
];

const PRESETS: { name: string; patch: Partial<FormState> }[] = [
  {
    name: "Indian NCD",
    patch: { couponPercent: "8.25", frequency: "2", dayCount: "ACT_ACT_SEBI" },
  },
  {
    name: "G-Sec",
    patch: { couponPercent: "6.5", frequency: "2", dayCount: "THIRTY_E_360" },
  },
  {
    name: "Zero-coupon",
    patch: { couponPercent: "0", frequency: "0", dayCount: "ACT_365F" },
  },
  { name: "Quarterly", patch: { frequency: "4" } },
];

const VERBS: Record<Mode, string> = {
  price: "Price",
  yield: "Solve the yield for",
  risk: "Measure the risk of",
  schedule: "Show the cash flows for",
  batch: "Price",
};

type SentenceProps = {
  form: FormState;
  mode: Mode;
  conventions: Conventions | null;
  advancedOpen: boolean;
  onChange: (patch: Partial<FormState>) => void;
  onToggleAdvanced: () => void;
};

/** The whole input surface, read as one sentence. */
export function Sentence({
  form,
  mode,
  conventions,
  advancedOpen,
  onChange,
  onToggleAdvanced,
}: SentenceProps) {
  const isZeroCoupon = form.frequency === "0";

  const dayCountOptions =
    conventions?.day_counts.map((item) => ({
      value: item.value,
      label: DAY_COUNT_LABELS[item.value] ?? item.value,
    })) ??
    Object.entries(DAY_COUNT_LABELS).map(([value, label]) => ({ value, label }));

  const bdcOptions =
    conventions?.business_day_conventions.map((item) => ({
      value: item.value,
      label: BDC_LABELS[item.value] ?? item.value,
    })) ??
    Object.entries(BDC_LABELS).map(([value, label]) => ({ value, label }));

  const frequencyOptions = (
    conventions?.frequencies.map((item) => ({
      value: String(item.value),
      label: item.label,
    })) ?? FALLBACK_FREQUENCIES.map((item) => ({ value: String(item.value), label: item.label }))
  );

  return (
    <div className="sentence-block">
      <p className="sentence" data-testid="sentence">
        <span>{VERBS[mode]} a </span>
        <Field
          id="face"
          label="Face value"
          value={form.face}
          onChange={(face) => onChange({ face })}
          hint="face"
          inputMode="decimal"
        />
        {isZeroCoupon ? (
          <>
            <span> face zero-coupon bond, issued </span>
            <Field
              id="issueDate"
              label="Issue date"
              type="date"
              value={form.issueDate}
              onChange={(issueDate) => onChange({ issueDate })}
              hint="issue"
            />
            <span>, redeemed at </span>
            <Field
              id="redemption"
              label="Redemption amount"
              value={form.redemption}
              onChange={(redemption) => onChange({ redemption })}
              hint="redemption"
              inputMode="decimal"
            />
            <span> on </span>
            <Field
              id="maturityDate"
              label="Maturity date"
              type="date"
              value={form.maturityDate}
              onChange={(maturityDate) => onChange({ maturityDate })}
              hint="maturity"
            />
          </>
        ) : (
          <>
            <span> face </span>
            <Field
              id="couponPercent"
              label="Coupon rate in percent"
              value={form.couponPercent}
              onChange={(couponPercent) => onChange({ couponPercent })}
              suffix="% coupon bond"
              hint="coupon"
              inputMode="decimal"
            />
            <span> paying </span>
            <SelectField
              id="frequency"
              label="Coupon frequency"
              value={form.frequency}
              onChange={(frequency) => onChange({ frequency })}
              options={frequencyOptions}
              hint="frequency"
            />
            <span>, issued </span>
            <Field
              id="issueDate"
              label="Issue date"
              type="date"
              value={form.issueDate}
              onChange={(issueDate) => onChange({ issueDate })}
              hint="issue"
            />
            <span>, maturing </span>
            <Field
              id="maturityDate"
              label="Maturity date"
              type="date"
              value={form.maturityDate}
              onChange={(maturityDate) => onChange({ maturityDate })}
              hint="maturity"
            />
          </>
        )}
        <span>, on a </span>
        <SelectField
          id="dayCount"
          label="Day-count convention"
          value={form.dayCount}
          onChange={(dayCount) => onChange({ dayCount })}
          options={dayCountOptions}
          hint="dayCount"
        />
        <span> basis, settled </span>
        <Field
          id="settlement"
          label="Settlement date"
          type="date"
          value={form.settlement}
          onChange={(settlement) => onChange({ settlement })}
          hint="settlement"
        />
        {mode === "yield" ? (
          <>
            <span>, at a clean price of </span>
            <Field
              id="cleanPrice"
              label="Clean price per 100 face"
              value={form.cleanPrice}
              onChange={(cleanPrice) => onChange({ cleanPrice })}
              hint="price"
              inputMode="decimal"
            />
            <span>.</span>
          </>
        ) : mode === "schedule" ? (
          <span>.</span>
        ) : (
          <>
            <span>, at a yield of </span>
            <Field
              id="yieldPercent"
              label="Yield in percent"
              value={form.yieldPercent}
              onChange={(yieldPercent) => onChange({ yieldPercent })}
              suffix="%"
              hint="yield"
              inputMode="decimal"
            />
            <span>.</span>
          </>
        )}
      </p>

      <div className="sentence-tools">
        {isZeroCoupon ? (
          <span className="tools-field">
            <span className="presets-label">Coupons</span>
            <SelectField
              id="frequency"
              label="Coupon frequency"
              value={form.frequency}
              onChange={(frequency) => onChange({ frequency })}
              options={frequencyOptions}
              hint="frequency"
            />
          </span>
        ) : null}
        <div className="presets" aria-label="Presets">
          <span className="presets-label">Presets</span>
          {PRESETS.map((preset) => (
            <button
              key={preset.name}
              type="button"
              className="preset-button"
              onClick={() => onChange(preset.patch)}
            >
              {preset.name}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="quiet-button"
          aria-expanded={advancedOpen}
          onClick={onToggleAdvanced}
        >
          {advancedOpen ? "Fewer options" : "More options"}
        </button>
      </div>

      {advancedOpen ? (
        <div className="advanced">
          <div className="advanced-row">
            <span>Coupon business days</span>
            <SelectField
              id="couponBdc"
              label="Coupon business-day convention"
              value={form.couponBdc}
              onChange={(couponBdc) => onChange({ couponBdc })}
              options={bdcOptions}
              hint="bdc"
            />
          </div>
          <div className="advanced-row">
            <span>Maturity business days</span>
            <SelectField
              id="maturityBdc"
              label="Maturity business-day convention"
              value={form.maturityBdc}
              onChange={(maturityBdc) => onChange({ maturityBdc })}
              options={bdcOptions}
              hint="bdc"
            />
          </div>
          <div className="advanced-row">
            <span>End of month</span>
            <input
              id="endOfMonth"
              type="checkbox"
              className="checkbox"
              checked={form.endOfMonth}
              aria-label="End of month"
              onChange={(event) => onChange({ endOfMonth: event.target.checked })}
            />
          </div>
          <div className="advanced-row">
            <span>First coupon date</span>
            <Field
              id="firstCouponDate"
              label="First coupon date"
              type="date"
              value={form.firstCouponDate}
              onChange={(firstCouponDate) => onChange({ firstCouponDate })}
              hint="firstCoupon"
            />
          </div>
          <div className="advanced-row">
            <span>Redemption</span>
            <Field
              id="redemptionAdvanced"
              label="Redemption amount"
              value={form.redemption}
              onChange={(redemption) => onChange({ redemption })}
              hint="redemption"
              inputMode="decimal"
            />
          </div>
          <div className="advanced-row">
            <span>Compounding</span>
            <Field
              id="compounding"
              label="Compounding frequency per year"
              value={form.compounding}
              onChange={(compounding) => onChange({ compounding })}
              placeholder="default"
              hint="compounding"
              inputMode="numeric"
            />
          </div>
        </div>
      ) : null}
    </div>
  );
}
