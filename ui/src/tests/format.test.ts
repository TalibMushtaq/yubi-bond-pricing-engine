import { describe, expect, it } from "vitest";

import {
  decimalToPercent,
  formatDisplay,
  isDecimalText,
  percentToDecimal,
} from "@/lib/format";

describe("formatDisplay", () => {
  it("groups thousands and keeps trailing zeros", () => {
    expect(formatDisplay("97.1000")).toBe("97.1000");
    expect(formatDisplay("1234567.8900")).toBe("1,234,567.8900");
    expect(formatDisplay("-1000")).toBe("-1,000");
    expect(formatDisplay("0.0825")).toBe("0.0825");
  });

  it("is idempotent", () => {
    const once = formatDisplay("1234.5000");
    expect(formatDisplay(once)).toBe(once);
  });
});

describe("percent and decimal conversion", () => {
  it("shifts the decimal point without touching float arithmetic", () => {
    expect(percentToDecimal("8.25")).toBe("0.0825");
    expect(percentToDecimal("8.2500")).toBe("0.082500");
    expect(percentToDecimal("100")).toBe("1.00");
    expect(percentToDecimal("0.065")).toBe("0.00065");
    expect(decimalToPercent("0.0825")).toBe("8.25");
    expect(decimalToPercent("1")).toBe("100");
    expect(decimalToPercent("0.000000")).toBe("0.0000");
  });

  it("round-trips every supplied digit", () => {
    for (const percent of ["0", "0.065", "7.1", "12.3456", "-2.5"]) {
      const expected = percent.replace(/^0+(?=\d)/, "");
      expect(decimalToPercent(percentToDecimal(percent))).toBe(expected);
    }
  });
});

describe("isDecimalText", () => {
  it("accepts fixed-point text and rejects numbers with units", () => {
    expect(isDecimalText("97.10")).toBe(true);
    expect(isDecimalText("-0.5")).toBe(true);
    expect(isDecimalText(".5")).toBe(true);
    expect(isDecimalText("7.1%")).toBe(false);
    expect(isDecimalText("1e-3")).toBe(false);
    expect(isDecimalText("")).toBe(false);
  });
});
