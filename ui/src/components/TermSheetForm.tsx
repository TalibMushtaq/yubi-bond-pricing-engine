"use client";

import type { Conventions } from "@/lib/schemas";
import type { FormState } from "@/lib/urlState";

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
  UNADJUSTED: "Unadjusted",
  FOLLOWING: "Following",
  MODIFIED_FOLLOWING: "Modified following",
  PRECEDING: "Preceding",
};

const FREQUENCIES = [
  { value: "0", label: "None" },
  { value: "1", label: "Annual" },
  { value: "2", label: "Semi" },
  { value: "4", label: "Quarterly" },
  { value: "12", label: "Monthly" },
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
    name: "Zero-Coupon",
    patch: { couponPercent: "0", frequency: "0", dayCount: "ACT_365F" },
  },
  { name: "Quarterly", patch: { frequency: "4" } },
];

type TermSheetFormProps = {
  form: FormState;
  conventions: Conventions | null;
  advancedOpen: boolean;
  onChange: (patch: Partial<FormState>) => void;
  onToggleAdvanced: () => void;
};

/** The structured term-sheet panel: instrument, schedule, pricing input. */
export function TermSheetForm({
  form,
  conventions,
  advancedOpen,
  onChange,
  onToggleAdvanced,
}: TermSheetFormProps) {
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

  return (
    <form className="term-sheet" onSubmit={(event) => event.preventDefault()}>
      <div className="preset-block">
        <span className="preset-label">Presets</span>
        <div className="preset-grid">
          {PRESETS.map((preset) => (
            <button
              key={preset.name}
              type="button"
              className="pill"
              onClick={() => onChange(preset.patch)}
            >
              {preset.name}
            </button>
          ))}
        </div>
      </div>

      <section className="form-section">
        <h2 className="form-section-title">Instrument</h2>
        <Field
          id="bondId"
          label="Bond ID"
          value={form.bondId}
          onChange={(bondId) => onChange({ bondId })}
        />
        <div className="form-row">
          <Field
            id="face"
            label="Face value"
            value={form.face}
            onChange={(face) =>
              onChange({
                face,
                ...(form.redemptionPinned ? {} : { redemption: face }),
              })
            }
            inputMode="decimal"
          />
          <Field
            id="redemption"
            label="Redemption"
            value={form.redemption}
            onChange={(redemption) =>
              onChange({
                redemption,
                redemptionPinned: redemption.trim() !== form.face.trim(),
              })
            }
            inputMode="decimal"
          />
        </div>
        {form.redemption.trim() !== form.face.trim() ? (
          <p className="form-warning" role="status">
            Redemption differs from face. Coupons are paid on face, so this clean
            price is not per 100 face.
          </p>
        ) : null}
        {isZeroCoupon ? null : (
          <Field
            id="couponPercent"
            label="Coupon rate"
            value={form.couponPercent}
            onChange={(couponPercent) => onChange({ couponPercent })}
            suffix="%"
            hint="coupon"
            inputMode="decimal"
          />
        )}
        <div className="form-field">
          <span className="form-label">
            <span>Coupon frequency</span>
          </span>
          <div className="freq-strip" role="group" aria-label="Coupon frequency">
            {FREQUENCIES.map((item) => (
              <button
                key={item.value}
                type="button"
                className="freq-button"
                aria-pressed={form.frequency === item.value}
                onClick={() => onChange({ frequency: item.value })}
              >
                <span className="freq-number">{item.value}</span>
                <span className="freq-name">{item.label}</span>
              </button>
            ))}
          </div>
        </div>
        {isZeroCoupon ? (
          <p className="form-note">
            Zero-coupon: no periodic coupons; the bond redeems at the redemption value.
          </p>
        ) : null}
      </section>

      <section className="form-section">
        <h2 className="form-section-title">Schedule &amp; conventions</h2>
        <div className="form-row">
          <Field
            id="issueDate"
            label="Issue date"
            type="date"
            value={form.issueDate}
            onChange={(issueDate) => onChange({ issueDate })}
            hint="issue"
          />
          <Field
            id="maturityDate"
            label="Maturity date"
            type="date"
            value={form.maturityDate}
            onChange={(maturityDate) => onChange({ maturityDate })}
            hint="maturity"
          />
        </div>
        <SelectField
          id="dayCount"
          label="Day count"
          value={form.dayCount}
          onChange={(dayCount) => onChange({ dayCount })}
          options={dayCountOptions}
          hint="dayCount"
        />
        <button
          type="button"
          className="link-button"
          aria-expanded={advancedOpen}
          onClick={onToggleAdvanced}
        >
          {advancedOpen ? "Hide advanced conventions" : "Advanced conventions"}
        </button>
        {advancedOpen ? (
          <div className="advanced-grid">
            <SelectField
              id="couponBdc"
              label="Coupon business days"
              value={form.couponBdc}
              onChange={(couponBdc) => onChange({ couponBdc })}
              options={bdcOptions}
              hint="bdc"
            />
            <SelectField
              id="maturityBdc"
              label="Maturity business days"
              value={form.maturityBdc}
              onChange={(maturityBdc) => onChange({ maturityBdc })}
              options={bdcOptions}
              hint="bdc"
            />
            <Field
              id="firstCouponDate"
              label="First coupon date"
              type="date"
              value={form.firstCouponDate}
              onChange={(firstCouponDate) => onChange({ firstCouponDate })}
              hint="firstCoupon"
            />
            <Field
              id="compounding"
              label="Compounding"
              value={form.compounding}
              onChange={(compounding) => onChange({ compounding })}
              placeholder="Coupon frequency"
              hint="compounding"
              inputMode="numeric"
            />
            <label className="checkbox-row">
              <input
                type="checkbox"
                className="checkbox"
                checked={form.endOfMonth}
                onChange={(event) => onChange({ endOfMonth: event.target.checked })}
              />
              <span>End-of-month schedule</span>
            </label>
          </div>
        ) : null}
      </section>

      <section className="form-section">
        <h2 className="form-section-title">Pricing input</h2>
        <div className="segmented" role="group" aria-label="Solve mode">
          <button
            type="button"
            aria-pressed={form.mode === "price"}
            onClick={() => onChange({ mode: "price" })}
          >
            Price
          </button>
          <button
            type="button"
            aria-pressed={form.mode === "yield"}
            onClick={() => onChange({ mode: "yield" })}
          >
            Yield
          </button>
        </div>
        {form.mode === "price" ? (
          <Field
            id="yieldPercent"
            label="Yield to maturity"
            value={form.yieldPercent}
            onChange={(yieldPercent) => onChange({ yieldPercent })}
            suffix="%"
            hint="yield"
            inputMode="decimal"
          />
        ) : (
          <Field
            id="cleanPrice"
            label="Clean price"
            value={form.cleanPrice}
            onChange={(cleanPrice) => onChange({ cleanPrice })}
            hint="price"
            inputMode="decimal"
          />
        )}
        <Field
          id="settlement"
          label="Settlement date"
          type="date"
          value={form.settlement}
          onChange={(settlement) => onChange({ settlement })}
          hint="settlement"
        />
      </section>
    </form>
  );
}
