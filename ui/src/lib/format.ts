/**
 * String-only decimal helpers.
 *
 * Financial decimals never pass through `Number` here: percent/decimal conversion
 * and display formatting are pure string operations, so trailing zeros and exact
 * digits survive a round trip.
 */

type Parts = { sign: string; int: string; frac: string };

function splitDecimal(value: string): Parts {
  const trimmed = value.trim().replace(/,/g, "");
  const sign = trimmed.startsWith("-") ? "-" : trimmed.startsWith("+") ? "" : "";
  const body = sign ? trimmed.slice(1) : trimmed;
  const [intPart = "0", fracPart = ""] = body.split(".");
  return { sign, int: intPart === "" ? "0" : intPart, frac: fracPart };
}

function placePoint(sign: string, digits: string, point: number): string {
  if (point <= 0) {
    return `${sign}0.${"0".repeat(-point)}${digits}`;
  }
  if (point >= digits.length) {
    return `${sign}${digits}${"0".repeat(point - digits.length)}`;
  }
  return `${sign}${digits.slice(0, point)}.${digits.slice(point)}`;
}

function stripLeadingZeros(value: string): string {
  const sign = value.startsWith("-") ? "-" : "";
  const body = sign ? value.slice(1) : value;
  const [intPart, ...rest] = body.split(".");
  const trimmed = intPart.replace(/^0+(?=\d)/, "");
  return sign + (rest.length > 0 ? `${trimmed}.${rest.join(".")}` : trimmed);
}

/** "8.25" percent -> "0.0825" decimal, keeping every supplied digit. */
export function percentToDecimal(percent: string): string {
  const { sign, int, frac } = splitDecimal(percent);
  return placePoint(sign, int + frac, int.length - 2);
}

/** "0.0825" decimal -> "8.25" percent, keeping every supplied digit. */
export function decimalToPercent(decimal: string): string {
  const { sign, int, frac } = splitDecimal(decimal);
  return stripLeadingZeros(placePoint(sign, int + frac, int.length + 2));
}

/** Group the integer part with commas; never drop or add fractional digits. */
export function formatDisplay(value: string): string {
  const { sign, int, frac } = splitDecimal(value);
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${sign}${grouped}${frac.length > 0 ? `.${frac}` : ""}`;
}

/** True when the text is a plain fixed-point decimal the engine will accept. */
export function isDecimalText(value: string): boolean {
  return /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(value.trim());
}

/** Day-count enum values are wire identifiers; this is the display-facing label. */
export const DAY_COUNT_LABELS: Record<string, string> = {
  ACT_ACT_SEBI: "ACT/ACT SEBI",
  THIRTY_E_360: "30E/360",
  THIRTY_360_US: "30/360 US",
  ACT_365F: "ACT/365F",
  ACT_360: "ACT/360",
  ACT_ACT_ICMA: "ACT/ACT ICMA",
  ACT_ACT_ISDA: "ACT/ACT ISDA",
};

/**
 * Human-readable day-count label for display only.
 *
 * API payloads keep the raw enum so transports and golden fixtures stay
 * byte-identical; unknown values fall through unchanged rather than guessing.
 */
export function dayCountLabel(value: string): string {
  return DAY_COUNT_LABELS[value] ?? value;
}

const DIGIT_RUN = "0123456789";

function incrementDigits(digits: string): string {
  const chars = digits.split("");
  let index = chars.length - 1;
  while (index >= 0) {
    if (chars[index] === "9") {
      chars[index] = "0";
      index -= 1;
    } else {
      chars[index] = DIGIT_RUN[DIGIT_RUN.indexOf(chars[index]) + 1];
      return chars.join("");
    }
  }
  return `1${chars.join("")}`;
}

/**
 * Format a decimal string to a fixed number of places using only string
 * arithmetic. Rounds half away from zero; never touches `Number`.
 */
export function formatFixed(value: string, places: number): string {
  if (!Number.isInteger(places) || places < 0) {
    throw new Error("places must be a non-negative integer");
  }
  const { sign, int, frac } = splitDecimal(value);
  const digits = int + frac;
  const cut = int.length + places;
  let kept = digits.slice(0, cut).padEnd(cut, "0");
  if (digits.charAt(cut) >= "5") {
    kept = incrementDigits(kept);
  }
  const shift = kept.length - cut;
  const intLength = int.length + shift;
  const intPart = kept.slice(0, intLength).replace(/^0+(?=\d)/, "");
  const fracPart = kept.slice(intLength);
  const isZero = /^0*$/.test(intPart) && /^0*$/.test(fracPart);
  const prefix = isZero ? "" : sign;
  return places > 0 ? `${prefix}${intPart}.${fracPart}` : `${prefix}${intPart}`;
}

type Normalized = { negative: boolean; int: string; frac: string };

function normalizeDecimal(value: string): Normalized {
  const { sign, int, frac } = splitDecimal(value);
  const intPart = int.replace(/^0+(?=\d)/, "");
  const fracPart = frac.replace(/0+$/, "");
  const negative = sign === "-" && !(intPart === "0" && fracPart === "");
  return { negative, int: intPart, frac: fracPart };
}

function compareMagnitude(left: Normalized, right: Normalized): number {
  if (left.int.length !== right.int.length) {
    return left.int.length < right.int.length ? -1 : 1;
  }
  if (left.int !== right.int) {
    return left.int < right.int ? -1 : 1;
  }
  const width = Math.max(left.frac.length, right.frac.length);
  const leftFrac = left.frac.padEnd(width, "0");
  const rightFrac = right.frac.padEnd(width, "0");
  if (leftFrac === rightFrac) {
    return 0;
  }
  return leftFrac < rightFrac ? -1 : 1;
}

/** Compare two decimal strings exactly, without converting them to Number. */
export function compareDecimalText(left: string, right: string): number {
  const a = normalizeDecimal(left);
  const b = normalizeDecimal(right);
  if (a.negative !== b.negative) {
    return a.negative ? -1 : 1;
  }
  const magnitude = compareMagnitude(a, b);
  return a.negative ? -magnitude : magnitude;
}

/** Alias used by the risk cues; same exact, Number-free comparison. */
export const compareDecStr = compareDecimalText;

/** Classify a clean price against the bond's own face value. */
export function priceClass(
  clean: string,
  face: string,
): "discount" | "par" | "premium" {
  const comparison = compareDecimalText(clean, face);
  if (comparison < 0) {
    return "discount";
  }
  if (comparison > 0) {
    return "premium";
  }
  return "par";
}

const RISKY_PREFIX = /^[=+\-@\t\r]/;

/** Prefix spreadsheet-dangerous cells so Excel cannot execute them. */
export function guardCell(value: string): string {
  return RISKY_PREFIX.test(value) ? `'${value}` : value;
}
