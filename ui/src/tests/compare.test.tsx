import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ComparePanel } from "@/components/ComparePanel";
import type { SelectedBond } from "@/lib/portfolio";
import type { BondWire } from "@/lib/schemas";

function bond(id: string): BondWire {
  return {
    bond_id: id,
    face: "100",
    coupon_rate: "0.08",
    frequency: 2,
    issue_date: "2020-01-15",
    maturity_date: "2030-01-15",
    day_count: "ACT_365F",
    coupon_bdc: "FOLLOWING",
    maturity_bdc: "PRECEDING",
    first_coupon_date: null,
    end_of_month: false,
    redemption: "100",
  };
}

function selected(id: string, overrides: Partial<SelectedBond> = {}): SelectedBond {
  return {
    key: `${id}:2025-06-16`,
    label: id,
    bond: bond(id),
    settlement: "2025-06-16",
    yield: "0.075",
    cleanPrice: "100.0000",
    dirtyPrice: "102.0000",
    accrued: "2.0000",
    risk: {
      modified_duration: "3.5000",
      convexity: "14.0000",
      dv01: "0.0300",
    },
    ...overrides,
  };
}

function curvePayload(id: string) {
  return {
    bond_id: id,
    settlement: "2025-06-16",
    points: [
      { yield: "0.070", price: "101.0" },
      { yield: "0.080", price: "99.0" },
    ],
    anchor: { yield: "0.075", price: "100.0" },
    tangent: {
      yield_start: "0.070",
      price_start: "101.0",
      yield_end: "0.080",
      price_end: "99.0",
      slope: "-200",
    },
    par_yield: "0.08",
    day_count_used: "ACT_365F",
  };
}

const RISK_BY_ID: Record<string, { mod: string; elasticity: string }> = {
  A: { mod: "6.0000", elasticity: "-0.20" },
  B: { mod: "2.0000", elasticity: "-0.90" },
  C: { mod: "3.5000", elasticity: "-0.50" },
};

function riskPayload(id: string) {
  const values = RISK_BY_ID[id] ?? { mod: "3.5000", elasticity: "-0.50" };
  return {
    bond_id: id,
    settlement: "2025-06-16",
    yield: "0.075",
    macaulay_duration: "4.0",
    modified_duration: values.mod,
    convexity: "14.0",
    dv01: "0.03",
    yield_elasticity: values.elasticity,
    day_count_used: "ACT_365F",
  };
}

function stubCurves() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      const body = JSON.parse(String(init.body)) as { bond: BondWire };
      const payload = url.endsWith("/risk")
        ? riskPayload(body.bond.bond_id)
        : curvePayload(body.bond.bond_id);
      return {
        ok: true,
        status: 200,
        json: async () => payload,
      };
    }),
  );
}

const SELECTION = [
  selected("A", {
    yield: "0.071",
    cleanPrice: "101.0000",
    risk: { modified_duration: "5.0000", convexity: "20.0", dv01: "0.05" },
  }),
  selected("B", {
    yield: "0.080",
    cleanPrice: "99.0000",
    risk: { modified_duration: "2.0000", convexity: "10.0", dv01: "0.02" },
  }),
  selected("C", {
    yield: "0.075",
    cleanPrice: "100.0000",
    risk: { modified_duration: "3.5000", convexity: "14.0", dv01: "0.03" },
  }),
];

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ComparePanel", () => {
  it("renders the matrix and marks the highest yield and lowest price", async () => {
    stubCurves();
    render(
      <ComparePanel selection={SELECTION} onRemove={() => {}} onClose={() => {}} />,
    );

    expect(screen.getByText("Compare 3 bonds")).toBeInTheDocument();

    const yieldRow = screen.getByRole("row", { name: /^Yield \d/ });
    const yieldCells = within(yieldRow).getAllByRole("cell");
    expect(yieldCells[1]).toHaveClass("best");
    expect(yieldCells[0]).not.toHaveClass("best");

    const cleanRow = screen.getByRole("row", { name: /^Clean price/ });
    const cleanCells = within(cleanRow).getAllByRole("cell");
    expect(cleanCells[1]).toHaveClass("best");

    await waitFor(() =>
      expect(document.querySelectorAll("path.curve-line")).toHaveLength(3),
    );
    expect(screen.getByText("Par 100")).toBeInTheDocument();
  });

  it("marks the shortest and longest duration", () => {
    stubCurves();
    render(
      <ComparePanel selection={SELECTION} onRemove={() => {}} onClose={() => {}} />,
    );

    const row = screen.getByRole("row", { name: /^Modified duration/ });
    const cells = within(row).getAllByRole("cell");

    expect(cells[0]).toHaveClass("best");
    expect(cells[1]).toHaveClass("best");
    expect(cells[2]).not.toHaveClass("best");
  });

  it("marks modified duration and elasticity with tier pills", async () => {
    stubCurves();
    render(
      <ComparePanel selection={SELECTION} onRemove={() => {}} onClose={() => {}} />,
    );

    await waitFor(() => {
      const elasticity = screen.getByRole("row", { name: /^Yield elasticity/ });
      expect(within(elasticity).getAllByText("HIGH").length).toBeGreaterThan(0);
    });

    const duration = screen.getByRole("row", { name: /^Modified duration/ });
    expect(within(duration).getAllByText("ELEVATED").length).toBeGreaterThan(0);
    expect(within(duration).getAllByText("LOW").length).toBeGreaterThan(0);
  });

  it("toggles a series from the legend", async () => {
    stubCurves();
    const user = userEvent.setup();
    render(
      <ComparePanel selection={SELECTION} onRemove={() => {}} onClose={() => {}} />,
    );

    await waitFor(() =>
      expect(document.querySelectorAll("path.curve-line")).toHaveLength(3),
    );

    const legend = screen.getByRole("button", { name: "A" });
    await user.click(legend);

    expect(legend).toHaveAttribute("aria-pressed", "false");
    expect(document.querySelectorAll("path.curve-line")).toHaveLength(2);
  });

  it("shows a dash when risk metrics are missing", () => {
    stubCurves();
    render(
      <ComparePanel
        selection={[
          selected("A", {
            risk: { modified_duration: null, convexity: null, dv01: null },
          }),
          selected("B"),
        ]}
        onRemove={() => {}}
        onClose={() => {}}
      />,
    );

    const row = screen.getByRole("row", { name: /^Modified duration/ });
    expect(within(row).getAllByRole("cell")[0]).toHaveTextContent("—");
  });

  it("removes a bond from the comparison", async () => {
    stubCurves();
    const user = userEvent.setup();
    const onRemove = vi.fn();
    render(
      <ComparePanel selection={SELECTION} onRemove={onRemove} onClose={() => {}} />,
    );

    const header = screen.getByRole("columnheader", { name: /^A/ });
    await user.click(within(header).getByRole("button", { name: "Remove" }));

    expect(onRemove).toHaveBeenCalledWith(SELECTION[0].key);
  });
});
