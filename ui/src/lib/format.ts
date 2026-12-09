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
