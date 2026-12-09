/** Plain-language explanations for every financial term in the sentence. */
export const hints = {
  face: "Face value is the principal the coupon is paid on, normally 100 per bond.",
  coupon:
    "The annual coupon as a percentage of face. 6.5% pays 6.50 per 100 face each year, split by the payment frequency.",
  frequency:
    "How often coupons are paid. None means a zero-coupon bond: no coupons, just redemption at maturity.",
  issue: "The date the bond starts accruing interest.",
  maturity: "The date the principal is repaid. It must be after the issue date.",
  dayCount:
    "The convention that turns calendar days into a year fraction, which drives accrued interest and discounting.",
  settlement: "The date the trade settles and accrued interest is measured.",
  yield:
    "Yield to maturity: the single annual discount rate that reproduces every remaining cash flow.",
  price:
    "Clean price excludes accrued interest. Dirty price is clean plus accrued, and is what the cash flows actually discount to.",
  bdc: "How a coupon or maturity date that falls on a weekend is moved.",
  firstCoupon:
    "An optional first coupon date, used when the first coupon period is a stub.",
  redemption: "The amount repaid at maturity per 100 face.",
  compounding:
    "How many times a year the yield compounds. Leave blank to use the coupon frequency.",
  tangent:
    "The dashed line is the first-order duration tangent at the current yield, computed by the engine.",
} as const;

export type HintKey = keyof typeof hints;
