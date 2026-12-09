/**
 * Risk-tier classification for the visual cues.
 *
 * Every tier decision is a pure string-decimal comparison. `Number` is used only
 * to place the 0–100% marker on the gauge, never to decide a band.
 */

import { compareDecStr } from "./format";

export type RiskTone = "emerald" | "amber" | "orange" | "red" | "neutral";
export type RiskLevel = "low" | "moderate" | "elevated" | "high" | "neutral";

export type RiskCue = {
  level: RiskLevel;
  label: string;
  tone: RiskTone;
  positionPct: number;
  explanation: string;
};

export type RiskMetric =
  | "modified_duration"
  | "yield_elasticity"
  | "dv01"
  | "convexity"
  | "macaulay_duration";

const EMPTY_LABEL = "—";

function neutral(explanation = "No value available."): RiskCue {
  return {
    level: "neutral",
    label: EMPTY_LABEL,
    tone: "neutral",
    positionPct: 0,
    explanation,
  };
}

function clampPct(value: number): number {
  if (!Number.isFinite(value)) {
    return 0;
  }
  return Math.min(100, Math.max(0, value));
}

/** Marker position only; never used for classification. */
function markerPct(value: string, max: string): number {
  return clampPct((Number(value) / Number(max)) * 100);
}

type DecimalParts = { negative: boolean; int: string; frac: string };

function parts(value: string): DecimalParts {
  const text = value.trim().replace(/,/g, "");
  const negative = text.startsWith("-");
  const body = negative || text.startsWith("+") ? text.slice(1) : text;
  const [int = "0", frac = ""] = body.split(".");
  return { negative, int: int === "" ? "0" : int, frac };
}

function absDecStr(value: string): string {
  return value.trim().replace(/^[-+]/, "");
}

/** Move the decimal point right, i.e. multiply by a power of ten, exactly. */
function shiftPointRight(value: string, places: number): string {
  const { negative, int, frac } = parts(value);
  const digits = int + frac;
  const point = int.length + places;
  const whole = digits.slice(0, point).padEnd(point, "0");
  const rest = digits.slice(point);
  return `${negative ? "-" : ""}${whole}${rest === "" ? "" : `.${rest}`}`;
}

/** Exact decimal multiplication on digit strings (no floating point). */
function multiplyDec(leftText: string, rightText: string): string {
  const left = parts(leftText);
  const right = parts(rightText);
  const leftDigits = (left.int + left.frac).replace(/^0+/, "") || "0";
  const rightDigits = (right.int + right.frac).replace(/^0+/, "") || "0";
  // Schoolbook digit multiplication: only single digits are handled as small
  // integers; no financial decimal string is ever coerced to Number.
  const out = new Array<number>(leftDigits.length + rightDigits.length).fill(0);

  for (let i = leftDigits.length - 1; i >= 0; i -= 1) {
    for (let j = rightDigits.length - 1; j >= 0; j -= 1) {
      out[i + j + 1] += Number(leftDigits[i]) * Number(rightDigits[j]);
    }
  }
  for (let i = out.length - 1; i > 0; i -= 1) {
    out[i - 1] += Math.floor(out[i] / 10);
    out[i] %= 10;
  }

  const digits = out.join("").replace(/^0+(?=\d)/, "");
  const scale = left.frac.length + right.frac.length;
  const padded = digits.padStart(scale + 1, "0");
  const point = padded.length - scale;
  const whole = padded.slice(0, point);
  const frac = padded.slice(point);
  const negative = left.negative !== right.negative && /[1-9]/.test(digits);
  return `${negative ? "-" : ""}${whole}${frac === "" ? "" : `.${frac}`}`;
}

/** Modified duration: rate sensitivity in years. */
export function modifiedDurationCue(value: string | null | undefined): RiskCue {
  if (value === null || value === undefined || value.trim() === "") {
    return neutral();
  }
  const text = value.trim();
  if (compareDecStr(text, "3.0") < 0) {
    return {
      level: "low",
      label: "LOW",
      tone: "emerald",
      positionPct: markerPct(text, "12"),
      explanation: `Modified duration ${text} yr is below 3.0 yr: low rate sensitivity.`,
    };
  }
  if (compareDecStr(text, "5.5") < 0) {
    return {
      level: "moderate",
      label: "MOD",
      tone: "amber",
      positionPct: markerPct(text, "12"),
      explanation: `Modified duration ${text} yr is in the 3.0 to <5.5 yr band: moderate rate sensitivity.`,
    };
  }
  if (compareDecStr(text, "7.5") < 0) {
    return {
      level: "elevated",
      label: "ELEVATED",
      tone: "orange",
      positionPct: markerPct(text, "12"),
      explanation: `Modified duration ${text} yr is in the 5.5 to <7.5 yr band: elevated rate sensitivity.`,
    };
  }
  return {
    level: "high",
    label: "HIGH",
    tone: "red",
    positionPct: markerPct(text, "12"),
    explanation: `Modified duration ${text} yr is 7.5 yr or more: high rate sensitivity.`,
  };
}

/** Yield elasticity, classified on the absolute magnitude. */
export function yieldElasticityCue(value: string | null | undefined): RiskCue {
  if (value === null || value === undefined || value.trim() === "") {
    return neutral();
  }
  const magnitude = absDecStr(value);
  if (compareDecStr(magnitude, "0.25") < 0) {
    return {
      level: "low",
      label: "LOW",
      tone: "emerald",
      positionPct: markerPct(magnitude, "1.0"),
      explanation: `|ε| ${magnitude} is below 0.25: low yield sensitivity.`,
    };
  }
  if (compareDecStr(magnitude, "0.50") < 0) {
    return {
      level: "moderate",
      label: "MOD",
      tone: "amber",
      positionPct: markerPct(magnitude, "1.0"),
      explanation: `|ε| ${magnitude} is in the 0.25 to <0.50 band: moderate yield sensitivity.`,
    };
  }
  if (compareDecStr(magnitude, "0.75") < 0) {
    return {
      level: "elevated",
      label: "ELEVATED",
      tone: "orange",
      positionPct: markerPct(magnitude, "1.0"),
      explanation: `|ε| ${magnitude} is in the 0.50 to <0.75 band: elevated yield sensitivity.`,
    };
  }
  return {
    level: "high",
    label: "HIGH",
    tone: "red",
    positionPct: markerPct(magnitude, "1.0"),
    explanation: `|ε| ${magnitude} is 0.75 or more: high yield sensitivity.`,
  };
}

/** DV01, normalised to 100 face before comparing with the thresholds. */
export function dv01Cue(
  value: string | null | undefined,
  face: string | null | undefined,
): RiskCue {
  if (value === null || value === undefined || value.trim() === "") {
    return neutral();
  }
  const text = value.trim();
  const faceText =
    face !== null &&
    face !== undefined &&
    face.trim() !== "" &&
    compareDecStr(face.trim(), "0") > 0
      ? face.trim()
      : "100";

  // dv01 * 100 >= threshold * face  <=>  dv01 per 100 face >= threshold
  const scaled = shiftPointRight(text, 2);
  const atLeast = (threshold: string) =>
    compareDecStr(scaled, multiplyDec(threshold, faceText)) >= 0;

  // Marker position only; the band decision above is string-exact.
  const per100 = (Number(text) * 100) / Number(faceText);
  const positionPct = clampPct((per100 / 0.12) * 100);
  const prefix = `DV01 ${text} on face ${faceText}`;

  if (!atLeast("0.03")) {
    return {
      level: "low",
      label: "LOW",
      tone: "emerald",
      positionPct,
      explanation: `${prefix} is below 0.03 per 100 face: low rate sensitivity.`,
    };
  }
  if (!atLeast("0.055")) {
    return {
      level: "moderate",
      label: "MOD",
      tone: "amber",
      positionPct,
      explanation: `${prefix} is in the 0.03 to <0.055 band per 100 face: moderate rate sensitivity.`,
    };
  }
  if (!atLeast("0.08")) {
    return {
      level: "elevated",
      label: "ELEVATED",
      tone: "orange",
      positionPct,
      explanation: `${prefix} is in the 0.055 to <0.08 band per 100 face: elevated rate sensitivity.`,
    };
  }
  return {
    level: "high",
    label: "HIGH",
    tone: "red",
    positionPct,
    explanation: `${prefix} is 0.08 or more per 100 face: high rate sensitivity.`,
  };
}

/** Convexity: higher positive curvature is a favourable cushion. */
export function convexityCue(value: string | null | undefined): RiskCue {
  if (value === null || value === undefined || value.trim() === "") {
    return neutral();
  }
  const text = value.trim();
  if (compareDecStr(text, "0") < 0) {
    return {
      level: "high",
      label: "NEGATIVE",
      tone: "red",
      positionPct: 0,
      explanation: `Convexity ${text} is negative: price curvature works against the holder.`,
    };
  }
  if (compareDecStr(text, "10") < 0) {
    return {
      level: "moderate",
      label: "LOW",
      tone: "amber",
      positionPct: markerPct(text, "60"),
      explanation: `Convexity ${text} is below 10: a modest curvature cushion.`,
    };
  }
  if (compareDecStr(text, "30") < 0) {
    return {
      level: "low",
      label: "GOOD",
      tone: "emerald",
      positionPct: markerPct(text, "60"),
      explanation: `Convexity ${text} is in the 10 to <30 band: a healthy curvature cushion.`,
    };
  }
  return {
    level: "low",
    label: "STRONG",
    tone: "emerald",
    positionPct: markerPct(text, "60"),
    explanation: `Convexity ${text} is 30 or more: a strong curvature cushion.`,
  };
}

/** Macaulay duration: neutral horizon tag only, no alarm colour. */
export function macaulayDurationCue(value: string | null | undefined): RiskCue {
  if (value === null || value === undefined || value.trim() === "") {
    return neutral();
  }
  const text = value.trim();
  const label =
    compareDecStr(text, "3") < 0 ? "SHORT" : compareDecStr(text, "7") < 0 ? "MID" : "LONG";
  return {
    level: "neutral",
    label,
    tone: "neutral",
    positionPct: markerPct(text, "12"),
    explanation: `Macaulay duration ${text} yr is a ${label.toLowerCase()} horizon (SHORT <3 yr, MID 3 to <7 yr, LONG >=7 yr).`,
  };
}

/** Dispatch by metric name for table and strip callers. */
export function riskCue(
  metric: RiskMetric,
  value: string | null | undefined,
  face?: string | null,
): RiskCue {
  switch (metric) {
    case "modified_duration":
      return modifiedDurationCue(value);
    case "yield_elasticity":
      return yieldElasticityCue(value);
    case "dv01":
      return dv01Cue(value, face);
    case "convexity":
      return convexityCue(value);
    case "macaulay_duration":
      return macaulayDurationCue(value);
  }
}
