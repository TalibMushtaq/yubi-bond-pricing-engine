import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { Curve } from "@/components/Curve";
import type { Curve as CurveData } from "@/lib/schemas";

const BASE: CurveData = {
  bond_id: "GEC-2030-30E",
  settlement: "2025-06-16",
  points: [
    { yield: "0.069", price: "98.50" },
    { yield: "0.070", price: "97.98" },
    { yield: "0.071", price: "97.47" },
    { yield: "0.072", price: "96.96" },
  ],
  anchor: { yield: "0.071", price: "97.47" },
  tangent: {
    yield_start: "0.069",
    price_start: "98.30",
    yield_end: "0.072",
    price_end: "97.05",
    slope: "-410.0",
  },
  par_yield: "0.065",
  day_count_used: "THIRTY_E_360",
};

function Harness() {
  const [anchorYield, setAnchorYield] = useState("0.071");
  const [price, setPrice] = useState("97.47");
  const live: CurveData = { ...BASE, anchor: { yield: anchorYield, price } };

  return (
    <Curve
      curve={live}
      onCommit={(yieldDecimal) => {
        setAnchorYield(yieldDecimal);
        setPrice("97.4200");
      }}
    />
  );
}

describe("Curve", () => {
  it("shows an approximate value while moving and the exact API value after release", () => {
    render(<Harness />);
    const handle = screen.getByRole("slider");

    fireEvent.keyDown(handle, { key: "ArrowRight" });
    expect(screen.getByTestId("curve-readout").textContent).toContain("≈");

    fireEvent.keyUp(handle, { key: "ArrowRight" });
    const readout = screen.getByTestId("curve-readout").textContent ?? "";
    expect(readout).not.toContain("≈");
    expect(readout).toContain("97.4200");
    expect(readout).toContain("7.11%");
  });

  it("labels the reference line from the bond", () => {
    render(
      <Curve
        curve={BASE}
        reference={{ value: "1000", label: "Par 1000" }}
        onCommit={() => {}}
      />,
    );

    expect(screen.getByText("Par 1000")).toBeInTheDocument();
  });

  it("exposes slider semantics", () => {
    render(<Harness />);
    const handle = screen.getByRole("slider");

    expect(handle).toHaveAttribute("aria-valuemin", "0.069");
    expect(handle).toHaveAttribute("aria-valuemax", "0.072");
    expect(handle).toHaveAttribute("aria-valuenow", "0.071");
    expect(handle.getAttribute("aria-valuetext")).toContain("7.10 percent");
  });

  it("ignores keys other than the arrow keys", () => {
    render(<Harness />);
    const handle = screen.getByRole("slider");

    fireEvent.keyDown(handle, { key: "Enter" });

    expect(screen.getByTestId("curve-readout").textContent).not.toContain("≈");
  });
});
