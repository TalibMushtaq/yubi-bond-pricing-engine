import { describe, expect, it } from "vitest";

import { formatIsoAsDayMonthYear, parseDayMonthYear } from "@/lib/dates";

describe("formatIsoAsDayMonthYear", () => {
  it("formats ISO dates as dd/mm/yyyy", () => {
    expect(formatIsoAsDayMonthYear("2025-06-16")).toBe("16/06/2025");
    expect(formatIsoAsDayMonthYear("2024-02-29")).toBe("29/02/2024");
    expect(formatIsoAsDayMonthYear("")).toBe("");
  });
});

describe("parseDayMonthYear", () => {
  it("parses dd/mm/yyyy and ISO dates to ISO", () => {
    expect(parseDayMonthYear("16/06/2025")).toBe("2025-06-16");
    expect(parseDayMonthYear("1/2/2025")).toBe("2025-02-01");
    expect(parseDayMonthYear("2025-06-16")).toBe("2025-06-16");
  });

  it("rejects impossible dates", () => {
    expect(parseDayMonthYear("31/02/2025")).toBeNull();
    expect(parseDayMonthYear("16/13/2025")).toBeNull();
    expect(parseDayMonthYear("00/06/2025")).toBeNull();
    expect(parseDayMonthYear("16-06-2025")).toBeNull();
    expect(parseDayMonthYear("")).toBeNull();
  });

  it("accepts 29 February only in leap years", () => {
    expect(parseDayMonthYear("29/02/2024")).toBe("2024-02-29");
    expect(parseDayMonthYear("29/02/2025")).toBeNull();
  });
});
