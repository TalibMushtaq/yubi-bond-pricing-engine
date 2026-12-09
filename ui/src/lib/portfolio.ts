/** Pure portfolio helpers: classification, filtering, sorting and export. */

import {
  compareDecimalText,
  compareDecStr,
  decimalToPercent,
  guardCell,
} from "./format";
import type { BatchRow, BatchRowResult, BondWire } from "./schemas";
import type { FormState } from "./urlState";

export type PortfolioFilter =
  | "all"
  | "valid"
  | "errors"
  | "discount"
  | "premium"
  | "high-risk";

export type SortKey =
  | "index"
  | "bond_id"
  | "coupon_rate"
  | "maturity_date"
  | "day_count"
  | "yield"
  | "clean_price"
  | "dirty_price"
  | "accrued_interest"
  | "modified_duration"
  | "dv01";

export type SortDirection = "asc" | "desc";

export type SelectedBond = {
  key: string;
  label: string;
  bond: BondWire;
  settlement: string;
  yield: string;
  cleanPrice: string | null;
  dirtyPrice: string | null;
  accrued: string | null;
  risk: {
    modified_duration: string | null;
    convexity: string | null;
    dv01: string | null;
  };
};

const DECIMAL_KEYS = new Set<SortKey>([
  "coupon_rate",
  "yield",
  "clean_price",
  "dirty_price",
  "accrued_interest",
  "modified_duration",
  "dv01",
]);

export const PAGE_SIZE = 50;

/** Rebuild the wire bond from a self-sufficient batch row. */
export function bondFromRow(row: BatchRowResult): BondWire {
  return {
    bond_id: row.bond_id,
    face: row.face,
    coupon_rate: row.coupon_rate,
    frequency: row.frequency,
    issue_date: row.issue_date,
    maturity_date: row.maturity_date,
    day_count: row.day_count,
    coupon_bdc: row.coupon_bdc,
    maturity_bdc: row.maturity_bdc,
    first_coupon_date: row.first_coupon_date,
    end_of_month: row.end_of_month,
    redemption: row.redemption,
  };
}

/** Discount, par or premium against the bond's own face value. */
export function rowPriceClass(
  row: BatchRow,
): "discount" | "par" | "premium" | null {
  if (!row.ok || row.result === null) {
    return null;
  }
  const comparison = compareDecimalText(row.result.clean_price, row.result.face);
  if (comparison < 0) {
    return "discount";
  }
  if (comparison > 0) {
    return "premium";
  }
  return "par";
}

/** Build the comparison entry for a priced row. */
export function selectedFromRow(row: BatchRow): SelectedBond | null {
  if (!row.ok || row.result === null) {
    return null;
  }
  const result = row.result;
  return {
    key: `${result.bond_id}:${result.settlement}`,
    label: result.bond_id,
    bond: bondFromRow(result),
    settlement: result.settlement,
    yield: result.yield,
    cleanPrice: result.clean_price,
    dirtyPrice: result.dirty_price,
    accrued: result.accrued_interest,
    risk: {
      modified_duration: result.modified_duration,
      convexity: result.convexity,
      dv01: result.dv01,
    },
  };
}

/** Map a priced row back onto the pricer form. */
export function rowToFormPatch(row: BatchRow): Partial<FormState> | null {
  if (!row.ok || row.result === null) {
    return null;
  }
  const result = row.result;
  return {
    face: result.face,
    couponPercent: decimalToPercent(result.coupon_rate),
    frequency: String(result.frequency),
    issueDate: result.issue_date,
    maturityDate: result.maturity_date,
    dayCount: result.day_count,
    settlement: result.settlement,
    yieldPercent: decimalToPercent(result.yield),
    couponBdc: result.coupon_bdc,
    maturityBdc: result.maturity_bdc,
    endOfMonth: result.end_of_month,
    firstCouponDate: result.first_coupon_date ?? "",
    redemption: result.redemption,
    redemptionPinned: result.redemption !== result.face,
    compounding: "",
    mode: "price",
  };
}

function sortValue(row: BatchRow, key: SortKey): string | null {
  if (key === "index") {
    return String(row.index);
  }
  if (key === "bond_id") {
    return row.bond_id;
  }
  if (row.result === null) {
    return null;
  }
  return row.result[key];
}

/** Filter by status/price bucket and by bond id or day-count text. */
export function filterRows(
  rows: BatchRow[],
  filter: PortfolioFilter,
  query: string,
): BatchRow[] {
  const needle = query.trim().toLowerCase();
  return rows.filter((row) => {
    if (needle !== "") {
      const haystack = `${row.bond_id ?? ""} ${row.result?.day_count ?? ""}`.toLowerCase();
      if (!haystack.includes(needle)) {
        return false;
      }
    }
    if (filter === "all") {
      return true;
    }
    if (filter === "valid") {
      return row.ok;
    }
    if (filter === "errors") {
      return !row.ok;
    }
    if (filter === "high-risk") {
      return (
        row.result !== null &&
        row.result.modified_duration !== null &&
        compareDecStr(row.result.modified_duration, "7.0") >= 0
      );
    }
    return rowPriceClass(row) === filter;
  });
}

/** Sort rows exactly; nulls stay last and ties keep input order. */
export function sortRows(
  rows: BatchRow[],
  key: SortKey,
  direction: SortDirection,
): BatchRow[] {
  const factor = direction === "asc" ? 1 : -1;
  return [...rows].sort((left, right) => {
    const a = sortValue(left, key);
    const b = sortValue(right, key);
    if (a === null && b === null) {
      return left.index - right.index;
    }
    if (a === null) {
      return 1;
    }
    if (b === null) {
      return -1;
    }
    let comparison: number;
    if (key === "index") {
      comparison = left.index - right.index;
    } else if (DECIMAL_KEYS.has(key)) {
      comparison = compareDecimalText(a, b);
    } else {
      comparison = a.localeCompare(b);
    }
    return comparison * factor || left.index - right.index;
  });
}

export type Page = {
  pageRows: BatchRow[];
  pageCount: number;
  page: number;
  total: number;
};

/** Slice one page, clamping the requested page into range. */
export function paginate(
  rows: BatchRow[],
  page: number,
  pageSize: number = PAGE_SIZE,
): Page {
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const safePage = Math.min(Math.max(1, page), pageCount);
  const start = (safePage - 1) * pageSize;
  return {
    pageRows: rows.slice(start, start + pageSize),
    pageCount,
    page: safePage,
    total: rows.length,
  };
}

const CSV_HEADER = [
  "row",
  "bond_id",
  "status",
  "coupon_rate",
  "maturity_date",
  "day_count",
  "frequency",
  "yield",
  "clean_price",
  "accrued_interest",
  "dirty_price",
  "modified_duration",
  "convexity",
  "dv01",
  "error",
];

/** Export rows to CSV with every cell quoted and formula-safe. */
export function rowsToCsv(rows: BatchRow[]): string {
  const lines = [CSV_HEADER];
  for (const row of rows) {
    const result = row.result;
    lines.push([
      String(row.index),
      row.bond_id ?? "",
      row.ok ? "ok" : "failed",
      result?.coupon_rate ?? "",
      result?.maturity_date ?? "",
      result?.day_count ?? "",
      result === null ? "" : String(result.frequency),
      result?.yield ?? "",
      result?.clean_price ?? "",
      result?.accrued_interest ?? "",
      result?.dirty_price ?? "",
      result?.modified_duration ?? "",
      result?.convexity ?? "",
      result?.dv01 ?? "",
      row.error?.message ?? "",
    ]);
  }
  return lines
    .map((line) =>
      line.map((cell) => `"${guardCell(cell).replace(/"/g, '""')}"`).join(","),
    )
    .join("\n");
}
