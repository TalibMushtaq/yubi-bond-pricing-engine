"use client";

import { useMemo, useState } from "react";

import { dayCountLabel, decimalToPercent, formatFixed } from "@/lib/format";
import { modifiedDurationCue } from "@/lib/riskCues";
import {
  PAGE_SIZE,
  filterRows,
  paginate,
  rowsToCsv,
  sortRows,
} from "@/lib/portfolio";
import type { PortfolioFilter, SortDirection, SortKey } from "@/lib/portfolio";
import type { BatchRow } from "@/lib/schemas";

import { RiskPill } from "./RiskPill";

const FILTERS: { value: PortfolioFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "valid", label: "Valid" },
  { value: "errors", label: "Errors" },
  { value: "discount", label: "Discount" },
  { value: "premium", label: "Premium" },
  { value: "high-risk", label: "High Risk" },
];

function downloadCsv(rows: BatchRow[]) {
  const blob = new Blob([rowsToCsv(rows)], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "portfolio-results.csv";
  anchor.click();
  URL.revokeObjectURL(url);
}

function percent(value: string): string {
  return `${formatFixed(decimalToPercent(value), 2)}%`;
}

type PortfolioTableProps = {
  rows: BatchRow[];
  selectedKeys: Set<string>;
  onToggleSelect: (row: BatchRow) => void;
  onOpenInPricer: (row: BatchRow) => void;
};

/** Sortable, filterable, paginated review table for a priced portfolio. */
export function PortfolioTable({
  rows,
  selectedKeys,
  onToggleSelect,
  onOpenInPricer,
}: PortfolioTableProps) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<PortfolioFilter>("all");
  const [sortKey, setSortKey] = useState<SortKey>("index");
  const [sortDir, setSortDir] = useState<SortDirection>("asc");
  const [page, setPage] = useState(1);

  const filtered = useMemo(
    () => filterRows(rows, filter, query),
    [rows, filter, query],
  );
  const sorted = useMemo(
    () => sortRows(filtered, sortKey, sortDir),
    [filtered, sortKey, sortDir],
  );
  const pageData = paginate(sorted, page, PAGE_SIZE);

  function changeFilter(next: PortfolioFilter) {
    setFilter(next);
    setPage(1);
  }

  function changeQuery(next: string) {
    setQuery(next);
    setPage(1);
  }

  function changeSort(next: SortKey) {
    if (next === sortKey) {
      setSortDir((current) => (current === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(next);
      setSortDir("asc");
    }
    setPage(1);
  }

  function header(key: SortKey, label: string, numeric = false) {
    const active = sortKey === key;
    return (
      <th
        scope="col"
        className={numeric ? "numeric" : undefined}
        aria-sort={
          active ? (sortDir === "asc" ? "ascending" : "descending") : "none"
        }
      >
        <button type="button" className="sort-button" onClick={() => changeSort(key)}>
          {label}
          <span className="sort-mark" aria-hidden="true">
            {active ? (sortDir === "asc" ? "▲" : "▼") : ""}
          </span>
        </button>
      </th>
    );
  }

  return (
    <div className="portfolio-table">
      <div className="table-toolbar">
        <input
          type="search"
          className="input search-input"
          placeholder="Search bond ID or day count"
          aria-label="Search portfolio"
          value={query}
          onChange={(event) => changeQuery(event.target.value)}
        />
        <div className="filter-pills" role="group" aria-label="Filter rows">
          {FILTERS.map((item) => (
            <button
              key={item.value}
              type="button"
              className="pill"
              aria-pressed={filter === item.value}
              onClick={() => changeFilter(item.value)}
            >
              {item.label}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="nav-button"
          onClick={() => downloadCsv(sorted)}
          disabled={sorted.length === 0}
        >
          Export Results CSV
        </button>
      </div>

      <div className="table-scroll">
        <table className="data-table portfolio-data">
          <thead>
            <tr>
              <th scope="col" className="select-cell">
                <span className="sr-only">Compare</span>
              </th>
              {header("bond_id", "Bond ID")}
              {header("coupon_rate", "Coupon", true)}
              {header("maturity_date", "Maturity")}
              {header("day_count", "Day count")}
              {header("yield", "Yield", true)}
              {header("clean_price", "Clean", true)}
              {header("dirty_price", "Dirty", true)}
              {header("accrued_interest", "Accrued", true)}
              {header("modified_duration", "Mod dur", true)}
              {header("dv01", "DV01", true)}
              <th scope="col" className="action-cell">
                <span className="sr-only">Action</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {pageData.pageRows.length === 0 ? (
              <tr>
                <td colSpan={12} className="empty-cell">
                  No rows match the current filter.
                </td>
              </tr>
            ) : null}
            {pageData.pageRows.map((row) => {
              const result = row.result;

              // Invalid CSV rows get one readable message across the numeric
              // columns instead of eight dashes and a red corner note.
              if (!row.ok || result === null) {
                return (
                  <tr key={row.index} className="row-error">
                    <td className="select-cell">
                      <input
                        type="checkbox"
                        className="checkbox"
                        aria-label={`Select ${row.bond_id ?? `row ${row.index}`}`}
                        checked={false}
                        disabled
                        readOnly
                      />
                    </td>
                    <td className="mono strong error-bond">
                      {row.bond_id ?? `Row ${row.index}`}
                      <span className="badge badge-invalid">Invalid</span>
                    </td>
                    <td colSpan={10} className="error-message">
                      <span className="error-row-index">Row {row.index}:</span>{" "}
                      {row.error?.message ?? "This row could not be priced."}
                    </td>
                  </tr>
                );
              }

              const key = `${result.bond_id}:${result.settlement}`;
              const selected = selectedKeys.has(key);
              return (
                <tr key={row.index} className={selected ? "row-selected" : undefined}>
                  <td className="select-cell">
                    <input
                      type="checkbox"
                      className="checkbox"
                      aria-label={`Select ${row.bond_id ?? `row ${row.index}`}`}
                      checked={selected}
                      onChange={() => onToggleSelect(row)}
                    />
                  </td>
                  <td className="mono strong">{row.bond_id ?? "—"}</td>
                  <td className="numeric mono">{percent(result.coupon_rate)}</td>
                  <td className="mono">{result.maturity_date}</td>
                  <td className="mono">{dayCountLabel(result.day_count)}</td>
                  <td className="numeric mono">{percent(result.yield)}</td>
                  <td className="numeric mono">{formatFixed(result.clean_price, 4)}</td>
                  <td className="numeric mono">{formatFixed(result.dirty_price, 4)}</td>
                  <td className="numeric mono">
                    {formatFixed(result.accrued_interest, 4)}
                  </td>
                  <td className="numeric mono">
                    {result.modified_duration === null ? (
                      "—"
                    ) : (
                      <span className="risk-cell">
                        {formatFixed(result.modified_duration, 4)}
                        <RiskPill
                          cue={modifiedDurationCue(result.modified_duration)}
                          dot
                        />
                      </span>
                    )}
                  </td>
                  <td className="numeric mono">
                    {result.dv01 === null ? "—" : formatFixed(result.dv01, 4)}
                  </td>
                  <td className="action-cell">
                    <button
                      type="button"
                      className="ghost-button"
                      aria-label="Open in Pricer"
                      onClick={() => onOpenInPricer(row)}
                    >
                      Open <span aria-hidden="true">→</span>
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="pagination">
        <span className="pagination-count">{pageData.total} rows</span>
        <div className="pagination-controls">
          <button
            type="button"
            className="nav-button"
            disabled={pageData.page <= 1}
            onClick={() => setPage((current) => Math.max(1, current - 1))}
          >
            Previous
          </button>
          <span className="pagination-page">
            Page {pageData.page} of {pageData.pageCount}
          </span>
          <button
            type="button"
            className="nav-button"
            disabled={pageData.page >= pageData.pageCount}
            onClick={() =>
              setPage((current) => Math.min(pageData.pageCount, current + 1))
            }
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
