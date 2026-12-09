import { describe, expect, it } from "vitest";

import { decodeState, defaultForm, encodeState } from "@/lib/urlState";

describe("url state", () => {
  it("round-trips every field losslessly", () => {
    const state = {
      ...defaultForm,
      mode: "yield" as const,
      couponPercent: "8.2500",
      yieldPercent: "7.1250",
      endOfMonth: true,
      firstCouponDate: "2021-01-15",
      compounding: "4",
      redemptionPinned: true,
    };

    expect(decodeState(encodeState(state))).toEqual(state);
  });

  it("keeps decimals as raw strings", () => {
    const encoded = encodeState({ ...defaultForm, yieldPercent: "7.1000" });

    expect(encoded).toContain("yieldPercent=7.1000");
    expect(decodeState(encoded).yieldPercent).toBe("7.1000");
  });

  it("falls back to defaults for missing or invalid values", () => {
    expect(decodeState("")).toEqual(defaultForm);
    expect(decodeState("?mode=nonsense&frequency=99").mode).toBe("price");
    expect(decodeState("?mode=nonsense&frequency=99").frequency).toBe("99");
  });

  it("accepts a leading question mark", () => {
    const encoded = encodeState({ ...defaultForm, mode: "yield" });

    expect(decodeState(`?${encoded}`).mode).toBe("yield");
  });
});
