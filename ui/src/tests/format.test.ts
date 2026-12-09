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

import { compareDecimalText, formatFixed, priceClass } from "@/lib/format";

describe("formatFixed", () => {
  it("rounds to the requested places with pure string arithmetic", () => {
    expect(formatFixed("97.4701887461", 4)).toBe("97.4702");
    expect(formatFixed("97.47004", 4)).toBe("97.4700");
    expect(formatFixed("99.9999", 2)).toBe("100.00");
    expect(formatFixed("0", 2)).toBe("0.00");
    expect(formatFixed("100", 2)).toBe("100.00");
    expect(formatFixed("1234.5", 0)).toBe("1235");
    expect(formatFixed("1234.4", 0)).toBe("1234");
  });

  it("rounds half away from zero and never emits negative zero", () => {
    expect(formatFixed("0.00005", 4)).toBe("0.0001");
    expect(formatFixed("-0.00005", 4)).toBe("-0.0001");
    expect(formatFixed("-0.00004", 4)).toBe("0.0000");
    expect(formatFixed("-0.29338", 4)).toBe("-0.2934");
  });

  it("preserves exact digits up to the requested precision", () => {
    const exact = "97.47018874607362060693714500218616581691";

    expect(formatFixed(exact, 4)).toBe("97.4702");
    expect(formatFixed(exact, 20)).toBe("97.47018874607362060694");
    expect(exact).toBe("97.47018874607362060693714500218616581691");
  });
});

describe("compareDecimalText", () => {
  it("orders decimals without converting them to Number", () => {
    expect(compareDecimalText("100", "99.99")).toBeGreaterThan(0);
    expect(compareDecimalText("0.071", "0.08")).toBeLessThan(0);
    expect(compareDecimalText("-0.1", "0.1")).toBeLessThan(0);
    expect(compareDecimalText("-0.05", "-0.1")).toBeGreaterThan(0);
    expect(compareDecimalText("100.0", "100")).toBe(0);
    expect(compareDecimalText("1,234.5", "1234.5")).toBe(0);
    expect(compareDecimalText("0", "-0.00")).toBe(0);
  });
});

describe("priceClass", () => {
  it("classifies against face value", () => {
    expect(priceClass("97.4", "100")).toBe("discount");
    expect(priceClass("100.00", "100")).toBe("par");
    expect(priceClass("101", "100")).toBe("premium");
  });
});
