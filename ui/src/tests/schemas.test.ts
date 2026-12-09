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

describe("batchSchema", () => {
  it("requires an error object on failed rows", () => {
    const base = {
      rows: [
        {
          index: 1,
          bond_id: "X",
          ok: false,
          result: null,
          error: { code: "invalid_term_sheet", message: "Bad.", field: "bond.coupon_rate" },
        },
      ],
      totals: { rows: 1, ok: 0, errors: 1, engine_ms: "1.234" },
    };

    expect(batchSchema.safeParse(base).success).toBe(true);
    expect(
      batchSchema.safeParse({
        ...base,
        rows: [{ index: 1, bond_id: "X", ok: false, result: null, error: null }],
      }).success,
    ).toBe(false);
  });
});
