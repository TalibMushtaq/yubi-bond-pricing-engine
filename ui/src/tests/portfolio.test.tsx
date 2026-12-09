import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { PortfolioTable } from "@/components/PortfolioTable";
import type { BatchRow, BatchRowResult } from "@/lib/schemas";

function makeResult(overrides: Partial<BatchRowResult> = {}): BatchRowResult {
  return {
    bond_id: "BOND",
    settlement: "2025-06-16",
    coupon_rate: "0.08",
    maturity_date: "2030-01-15",
    day_count: "ACT_365F",
    yield: "0.075",
    clean_price: "100.0000",
    accrued_interest: "2.0000",
    dirty_price: "102.0000",
    face: "100",
    frequency: 2,
    issue_date: "2020-01-15",
    coupon_bdc: "FOLLOWING",
    maturity_bdc: "PRECEDING",
    first_coupon_date: null,
    end_of_month: false,
    redemption: "100",
    modified_duration: "3.5000",
    convexity: "14.0000",
    dv01: "0.0300",
    ...overrides,
  };
}

function makeRow(index: number, overrides: Partial<BatchRowResult> = {}): BatchRow {
  const bondId = overrides.bond_id ?? `BOND-${String(index).padStart(3, "0")}`;
  return {
    index,
    bond_id: bondId,
    ok: true,
    result: makeResult({ bond_id: bondId, ...overrides }),
    error: null,
  };
}

function makeErrorRow(index: number): BatchRow {
  return {
    index,
    bond_id: "BAD-ROW",
    ok: false,
    result: null,
    error: {
      code: "invalid_term_sheet",
      message: "coupon_rate must be below 1",
      field: "bond.coupon_rate",
    },
  };
}

function firstBondId(): string | null {
  const rows = screen.getAllByRole("row");
  const cells = rows[1].querySelectorAll("td");
  return cells[1]?.textContent ?? null;
}

function renderTable(
  rows: BatchRow[],
  selectedKeys: Set<string> = new Set(),
) {
  const onToggleSelect = vi.fn();
  render(
    <PortfolioTable
      rows={rows}
      selectedKeys={selectedKeys}
      onToggleSelect={onToggleSelect}
      onOpenInPricer={() => {}}
    />,
  );
  return { onToggleSelect };
}

describe("PortfolioTable", () => {
  it("renders invalid rows as one readable message with an INVALID badge", () => {
    renderTable([makeRow(1), makeErrorRow(2)]);

    const row = screen.getByText("BAD-ROW").closest("tr");
    expect(row).toHaveClass("row-error");
    expect(within(row as HTMLElement).getByText("Invalid")).toHaveClass(
      "badge-invalid",
    );

    const message = within(row as HTMLElement).getByText(
      /coupon_rate must be below 1/,
    );
    expect(message).toHaveAttribute("colspan", "10");
    expect(message).toHaveClass("error-message");
    expect(within(row as HTMLElement).queryByText("—")).not.toBeInTheDocument();
  });

  it("right-aligns numeric headers and leaves text headers left", () => {
    renderTable([makeRow(1)]);

    for (const name of [/Coupon/, /Yield/, /Clean/, /Dirty/, /Accrued/, /Mod dur/, /DV01/]) {
      expect(screen.getByRole("columnheader", { name })).toHaveClass("numeric");
    }
    for (const name of [/Bond ID/, /Maturity/, /Day count/]) {
      expect(screen.getByRole("columnheader", { name })).not.toHaveClass(
        "numeric",
      );
    }
    expect(screen.getByRole("columnheader", { name: "Action" })).toHaveClass(
      "action-cell",
    );
  });

  it("shows human day-count labels and a compact open action", () => {
    renderTable([makeRow(1, { day_count: "THIRTY_E_360" })]);

    expect(screen.getByText("30E/360")).toBeInTheDocument();
    expect(screen.queryByText("THIRTY_E_360")).not.toBeInTheDocument();

    const open = screen.getByRole("button", { name: "Open in Pricer" });
    expect(open).toHaveClass("ghost-button");
    expect(open).toHaveTextContent("Open");
  });

  it("filters to failed rows only", async () => {
    const user = userEvent.setup();
    renderTable([makeRow(1), makeErrorRow(2)]);

    await user.click(screen.getByRole("button", { name: "Errors" }));

    expect(screen.queryByText("BOND-001")).not.toBeInTheDocument();
    expect(screen.getByText("BAD-ROW")).toBeInTheDocument();
  });

  it("filters discount and premium rows against face", async () => {
    const user = userEvent.setup();
    renderTable([
      makeRow(1, { bond_id: "DISC", clean_price: "97.0000" }),
      makeRow(2, { bond_id: "PAR", clean_price: "100.0000" }),
      makeRow(3, { bond_id: "PREM", clean_price: "101.0000" }),
    ]);

    await user.click(screen.getByRole("button", { name: "Discount" }));
    expect(screen.getByText("DISC")).toBeInTheDocument();
    expect(screen.queryByText("PAR")).not.toBeInTheDocument();
    expect(screen.queryByText("PREM")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Premium" }));
    expect(screen.getByText("PREM")).toBeInTheDocument();
    expect(screen.queryByText("DISC")).not.toBeInTheDocument();
  });

  it("filters high-risk durations at 7.0 years", async () => {
    const user = userEvent.setup();
    renderTable([
      makeRow(1, { bond_id: "DUR-690", modified_duration: "6.9" }),
      makeRow(2, { bond_id: "DUR-700", modified_duration: "7.0" }),
      makeRow(3, { bond_id: "DUR-NONE", modified_duration: null }),
    ]);

    await user.click(screen.getByRole("button", { name: "High Risk" }));

    expect(screen.getByText("DUR-700")).toBeInTheDocument();
    expect(screen.queryByText("DUR-690")).not.toBeInTheDocument();
    expect(screen.queryByText("DUR-NONE")).not.toBeInTheDocument();
  });

  it("shows a semantic tier pill beside modified duration", () => {
    renderTable([
      makeRow(1, { bond_id: "HIGH-DUR", modified_duration: "8.0" }),
      makeRow(2, { bond_id: "LOW-DUR", modified_duration: "2.0" }),
    ]);

    const high = screen.getByText("HIGH");
    expect(high).toHaveAttribute("title", expect.stringContaining("7.5"));
    expect(screen.getByText("LOW")).toBeInTheDocument();
  });

  it("searches bond id and day count", async () => {
    const user = userEvent.setup();
    renderTable([
      makeRow(1, { bond_id: "ALPHA", day_count: "ACT_365F" }),
      makeRow(2, { bond_id: "BETA", day_count: "THIRTY_E_360" }),
    ]);

    await user.type(screen.getByLabelText("Search portfolio"), "thirty");

    expect(screen.getByText("BETA")).toBeInTheDocument();
    expect(screen.queryByText("ALPHA")).not.toBeInTheDocument();
  });

  it("sorts decimals exactly, not lexicographically", async () => {
    const user = userEvent.setup();
    renderTable([
      makeRow(1, { bond_id: "NINETY", clean_price: "99.9000" }),
      makeRow(2, { bond_id: "HUNDRED", clean_price: "100.1000" }),
    ]);

    await user.click(screen.getByRole("button", { name: /Clean/ }));
    expect(firstBondId()).toBe("NINETY");

    await user.click(screen.getByRole("button", { name: /Clean/ }));
    expect(firstBondId()).toBe("HUNDRED");
  });

  it("paginates large portfolios at 50 rows per page", async () => {
    const user = userEvent.setup();
    const rows = Array.from({ length: 120 }, (_, index) => makeRow(index + 1));
    renderTable(rows);

    expect(screen.getByText("Page 1 of 3")).toBeInTheDocument();
    expect(screen.getAllByRole("row")).toHaveLength(51);

    await user.click(screen.getByRole("button", { name: "Next" }));

    expect(screen.getByText("Page 2 of 3")).toBeInTheDocument();
    expect(screen.getAllByRole("row")).toHaveLength(51);
  });

  it("selects a priced row for comparison", async () => {
    const user = userEvent.setup();
    const rows = [makeRow(1), makeRow(2)];
    const { onToggleSelect } = renderTable(rows);

    await user.click(screen.getByLabelText("Select BOND-001"));

    expect(onToggleSelect).toHaveBeenCalledWith(rows[0]);
  });

  it("disables selection on failed rows", () => {
    renderTable([makeErrorRow(1)]);

    expect(screen.getByLabelText("Select BAD-ROW")).toBeDisabled();
  });
});
