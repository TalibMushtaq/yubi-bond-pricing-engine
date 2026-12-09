/** ISO <-> dd/mm/yyyy helpers for the date inputs. */

const ISO = /^(\d{4})-(\d{2})-(\d{2})$/;
const DMY = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/;

function isValidDate(year: number, month: number, day: number): boolean {
  if (month < 1 || month > 12 || day < 1 || day > 31) {
    return false;
  }
  const date = new Date(Date.UTC(year, month - 1, day));
  return (
    date.getUTCFullYear() === year &&
    date.getUTCMonth() === month - 1 &&
    date.getUTCDate() === day
  );
}

/** "2025-06-16" -> "16/06/2025"; non-ISO text is returned unchanged. */
export function formatIsoAsDayMonthYear(iso: string): string {
  const match = ISO.exec(iso.trim());
  if (match === null) {
    return iso;
  }
  return `${match[3]}/${match[2]}/${match[1]}`;
}

/** "16/06/2025" (or an ISO date) -> "2025-06-16"; null when invalid. */
export function parseDayMonthYear(text: string): string | null {
  const trimmed = text.trim();

  const isoMatch = ISO.exec(trimmed);
  if (isoMatch !== null) {
    const year = Number(isoMatch[1]);
    const month = Number(isoMatch[2]);
    const day = Number(isoMatch[3]);
    return isValidDate(year, month, day) ? trimmed : null;
  }

  const match = DMY.exec(trimmed);
  if (match === null) {
    return null;
  }
  const day = Number(match[1]);
  const month = Number(match[2]);
  const year = Number(match[3]);
  if (!isValidDate(year, month, day)) {
    return null;
  }
  return `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}
