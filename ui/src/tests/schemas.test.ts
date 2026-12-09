import { describe, expect, it } from "vitest";

import {
  batchSchema,
  curveSchema,
  priceSchema,
  riskSchema,
  yieldSchema,
} from "@/lib/schemas";

const pricePayload = {
  bond_id: "GEC-2030-30E",
  settlement: "2025-06-16",
  yield: "0.071",
  clean_price: "97.4701887461",
  accrued_interest: "2.7263888889",
  dirty_price: "100.1965776350",
  day_count_used: "THIRTY_E_360",
  compounding: 2,
};

describe("priceSchema", () => {
  it("accepts exact string decimals", () => {
    expect(priceSchema.parse(pricePayload)).toEqual(pricePayload);
  });

  it("rejects numeric price and yield payloads", () => {
    const numeric = { ...pricePayload, yield: 0.071, clean_price: 97.4701887461 };
    expect(priceSchema.safeParse(numeric).success).toBe(false);
  });

  it("rejects a missing decimal field", () => {
    const { dirty_price: _dropped, ...rest } = pricePayload;
    expect(priceSchema.safeParse(rest).success).toBe(false);
  });
});

describe("yieldSchema and riskSchema", () => {
  it("reject numeric yields", () => {
    expect(
      yieldSchema.safeParse({
        bond_id: "X",
        settlement: "2025-06-16",
        clean_price: "97.4",
        yield: 0.071,
        day_count_used: "THIRTY_E_360",
      }).success,
    ).toBe(false);

    expect(
      riskSchema.safeParse({
        bond_id: "X",
        settlement: "2025-06-16",
        yield: 0.071,
        macaulay_duration: "4.2",
        modified_duration: "4.1",
        convexity: "21.1",
        dv01: "0.04",
        yield_elasticity: "-0.29",
        day_count_used: "THIRTY_E_360",
      }).success,
    ).toBe(false);
  });
});

describe("curveSchema", () => {
  it("accepts string points and a null par yield", () => {
    const parsed = curveSchema.parse({
      bond_id: "X",
      settlement: "2025-06-16",
      points: [{ yield: "0.07", price: "97.4" }],
      anchor: { yield: "0.07", price: "97.4" },
      tangent: {
        yield_start: "0.06",
        price_start: "98.0",
        yield_end: "0.08",
        price_end: "96.8",
        slope: "-400.1",
      },
      par_yield: null,
      day_count_used: "THIRTY_E_360",
    });

    expect(parsed.par_yield).toBeNull();
  });
});

const ROW_RESULT = {
  bond_id: "X",
  settlement: "2025-06-16",
  coupon_rate: "0.08",
  maturity_date: "2030-01-15",
  day_count: "ACT_365F",
  yield: "0.075",
  clean_price: "100.1",
  accrued_interest: "2.0",
  dirty_price: "102.1",
  face: "100",
  frequency: 2,
  issue_date: "2020-01-15",
  coupon_bdc: "FOLLOWING",
  maturity_bdc: "PRECEDING",
  first_coupon_date: null,
  end_of_month: false,
  redemption: "100",
  modified_duration: "3.5",
  convexity: "14.2",
  dv01: "0.03",
};

const TOTALS = {
  rows: 1,
  ok: 1,
  errors: 0,
  engine_ms: "1.234",
  min_clean_price: "100.1",
  max_clean_price: "100.1",
  avg_clean_price: "100.1",
  avg_yield: "0.075",
  discount_count: 0,
  par_count: 0,
  premium_count: 1,
};

describe("batchSchema", () => {
  it("accepts a priced row and the portfolio summary", () => {
    const parsed = batchSchema.parse({
      rows: [{ index: 1, bond_id: "X", ok: true, result: ROW_RESULT, error: null }],
      totals: TOTALS,
    });

    expect(parsed.rows[0].result?.clean_price).toBe("100.1");
    expect(parsed.totals.premium_count).toBe(1);
  });

  it("accepts null risk metrics when risk is not requested", () => {
    const parsed = batchSchema.parse({
      rows: [
        {
          index: 1,
          bond_id: "X",
          ok: true,
          result: { ...ROW_RESULT, modified_duration: null, convexity: null, dv01: null },
          error: null,
        },
      ],
      totals: TOTALS,
    });

    expect(parsed.rows[0].result?.modified_duration).toBeNull();
  });

  it("requires an error object on failed rows", () => {
    expect(
      batchSchema.safeParse({
        rows: [{ index: 1, bond_id: "X", ok: false, result: null, error: null }],
        totals: TOTALS,
      }).success,
    ).toBe(false);
  });

  it("requires a result on priced rows", () => {
    expect(
      batchSchema.safeParse({
        rows: [{ index: 1, bond_id: "X", ok: true, result: null, error: null }],
        totals: TOTALS,
      }).success,
    ).toBe(false);
  });

  it("rejects numeric summary values", () => {
    expect(
      batchSchema.safeParse({
        rows: [],
        totals: { ...TOTALS, avg_yield: 0.075 },
      }).success,
    ).toBe(false);
  });
});
