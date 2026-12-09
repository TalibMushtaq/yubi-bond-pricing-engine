import { describe, expect, it } from "vitest";

import {
  convexityCue,
  dv01Cue,
  macaulayDurationCue,
  modifiedDurationCue,
  riskCue,
  yieldElasticityCue,
} from "@/lib/riskCues";

describe("modifiedDurationCue", () => {
  it.each([
    ["2.999", "LOW", "emerald", "low"],
    ["3", "MOD", "amber", "moderate"],
    ["5.499", "MOD", "amber", "moderate"],
    ["5.5", "ELEVATED", "orange", "elevated"],
    ["7.499", "ELEVATED", "orange", "elevated"],
    ["7.5", "HIGH", "red", "high"],
    ["12", "HIGH", "red", "high"],
  ])("classifies %s as %s", (value, label, tone, level) => {
    const cue = modifiedDurationCue(value);
    expect(cue.label).toBe(label);
    expect(cue.tone).toBe(tone);
    expect(cue.level).toBe(level);
  });

  it("compares beyond float precision", () => {
    expect(
      modifiedDurationCue("7.499999999999999999999999999999").tone,
    ).toBe("orange");
    expect(
      modifiedDurationCue("7.500000000000000000000000000001").tone,
    ).toBe("red");
  });

  it("positions the marker on the 0 to 12 gauge", () => {
    expect(modifiedDurationCue("6").positionPct).toBeCloseTo(50, 6);
    expect(modifiedDurationCue("0").positionPct).toBe(0);
    expect(modifiedDurationCue("20").positionPct).toBe(100);
    expect(modifiedDurationCue("-1").positionPct).toBe(0);
  });

  it("names the exact band in the explanation", () => {
    expect(modifiedDurationCue("6").explanation).toContain("5.5 to <7.5");
  });
});

describe("yieldElasticityCue", () => {
  it.each([
    ["0.249", "LOW", "emerald"],
    ["0.25", "MOD", "amber"],
    ["-0.25", "MOD", "amber"],
    ["0.499", "MOD", "amber"],
    ["0.5", "ELEVATED", "orange"],
    ["-0.749", "ELEVATED", "orange"],
    ["0.75", "HIGH", "red"],
    ["-0.8", "HIGH", "red"],
  ])("classifies %s as %s", (value, label, tone) => {
    const cue = yieldElasticityCue(value);
    expect(cue.label).toBe(label);
    expect(cue.tone).toBe(tone);
  });

  it("uses the absolute magnitude for the gauge", () => {
    const cue = yieldElasticityCue("-0.6");
    expect(cue.tone).toBe("orange");
    expect(cue.positionPct).toBeCloseTo(60, 6);
  });
});

describe("dv01Cue", () => {
  it.each([
    ["0.0299", "100", "LOW"],
    ["0.03", "100", "MOD"],
    ["0.0549", "100", "MOD"],
    ["0.055", "100", "ELEVATED"],
    ["0.0799", "100", "ELEVATED"],
    ["0.08", "100", "HIGH"],
  ])("classifies %s on face %s as %s", (value, face, label) => {
    expect(dv01Cue(value, face).label).toBe(label);
  });

  it("normalises a 1000-face DV01 to 100 face", () => {
    expect(dv01Cue("0.29", "1000").label).toBe("LOW");
    expect(dv01Cue("0.3", "1000").label).toBe("MOD");
    expect(dv01Cue("0.55", "1000").label).toBe("ELEVATED");
    expect(dv01Cue("0.8", "1000").label).toBe("HIGH");
    expect(dv01Cue("0.8", "1000").positionPct).toBeCloseTo(66.6667, 3);
  });

  it("does not misclassify a 1000-face bond as high risk", () => {
    expect(dv01Cue("0.03", "1000").label).toBe("LOW");
    expect(dv01Cue("0.03", "100").label).toBe("MOD");
  });

  it("falls back to 100 face when face is missing or zero", () => {
    expect(dv01Cue("0.03", null).label).toBe("MOD");
    expect(dv01Cue("0.03", "0").label).toBe("MOD");
    expect(dv01Cue("0.03", "").label).toBe("MOD");
  });
});

describe("convexityCue", () => {
  it.each([
    ["-0.01", "NEGATIVE", "red"],
    ["-5", "NEGATIVE", "red"],
    ["0", "LOW", "amber"],
    ["9.999", "LOW", "amber"],
    ["10", "GOOD", "emerald"],
    ["29.999", "GOOD", "emerald"],
    ["30", "STRONG", "emerald"],
    ["60", "STRONG", "emerald"],
  ])("classifies %s as %s", (value, label, tone) => {
    const cue = convexityCue(value);
    expect(cue.label).toBe(label);
    expect(cue.tone).toBe(tone);
  });

  it("puts negative convexity at the left edge", () => {
    expect(convexityCue("-1").positionPct).toBe(0);
    expect(convexityCue("30").positionPct).toBeCloseTo(50, 6);
  });
});

describe("macaulayDurationCue", () => {
  it.each([
    ["2.999", "SHORT"],
    ["3", "MID"],
    ["6.999", "MID"],
    ["7", "LONG"],
  ])("tags %s as %s", (value, label) => {
    expect(macaulayDurationCue(value).label).toBe(label);
  });

  it("stays neutral, never alarming", () => {
    const cue = macaulayDurationCue("5");
    expect(cue.level).toBe("neutral");
    expect(cue.tone).toBe("neutral");
  });
});

describe("missing values and dispatch", () => {
  it("returns a neutral cue when a value is missing", () => {
    const cues = [
      modifiedDurationCue(null),
      yieldElasticityCue(undefined),
      dv01Cue(null, "100"),
      convexityCue(null),
      macaulayDurationCue(null),
    ];
    for (const cue of cues) {
      expect(cue.level).toBe("neutral");
      expect(cue.tone).toBe("neutral");
      expect(cue.label).toBe("—");
      expect(cue.positionPct).toBe(0);
    }
  });

  it("dispatches by metric name", () => {
    expect(riskCue("modified_duration", "6").label).toBe("ELEVATED");
    expect(riskCue("yield_elasticity", "-0.8").label).toBe("HIGH");
    expect(riskCue("dv01", "0.3", "1000").label).toBe("MOD");
    expect(riskCue("convexity", "12").label).toBe("GOOD");
    expect(riskCue("macaulay_duration", "8").label).toBe("LONG");
  });
});
