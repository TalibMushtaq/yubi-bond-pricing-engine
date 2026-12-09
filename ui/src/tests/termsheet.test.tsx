import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { TermSheetForm } from "@/components/TermSheetForm";
import type { FormState } from "@/lib/urlState";
import { defaultForm } from "@/lib/urlState";

function Harness() {
  const [form, setForm] = useState<FormState>(defaultForm);
  return (
    <TermSheetForm
      form={form}
      conventions={null}
      advancedOpen={false}
      onChange={(patch) => setForm((previous) => ({ ...previous, ...patch }))}
      onToggleAdvanced={() => {}}
    />
  );
}

describe("TermSheetForm", () => {
  it("hides the coupon field for a zero-coupon frequency", async () => {
    const user = userEvent.setup();
    render(<Harness />);

    expect(screen.getByLabelText("Coupon rate")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /None/ }));

    expect(screen.queryByLabelText("Coupon rate")).not.toBeInTheDocument();
    expect(screen.getByText(/Zero-coupon: no periodic coupons/)).toBeInTheDocument();
    expect(screen.getByLabelText("Redemption")).toBeInTheDocument();
  });

  it("keeps redemption synced to face until it is overridden", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const face = screen.getByLabelText("Face value");
    const redemption = screen.getByLabelText("Redemption");

    await user.clear(face);
    await user.type(face, "1000");

    expect(redemption).toHaveValue("1000");
    expect(
      screen.queryByText(/Redemption differs from face/),
    ).not.toBeInTheDocument();

    await user.clear(redemption);
    await user.type(redemption, "100");

    expect(screen.getByText(/Redemption differs from face/)).toBeInTheDocument();

    await user.clear(face);
    await user.type(face, "2000");

    expect(redemption).toHaveValue("100");
  });

  it("shows and edits dates as dd/mm/yyyy", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const issue = screen.getByLabelText("Issue date");

    expect(issue).toHaveValue("15/07/2020");

    await user.clear(issue);
    await user.type(issue, "16/06/2025");

    expect(issue).toHaveValue("16/06/2025");
  });

  it("reverts an impossible date on blur", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const issue = screen.getByLabelText("Issue date");

    await user.clear(issue);
    await user.type(issue, "31/02/2025");

    expect(issue).toHaveAttribute("aria-invalid", "true");

    await user.tab();

    expect(issue).toHaveValue("15/07/2020");
  });

  it("fills the form from a preset", async () => {
    const user = userEvent.setup();
    render(<Harness />);

    await user.click(screen.getByRole("button", { name: "Zero-Coupon" }));

    expect(screen.queryByLabelText("Coupon rate")).not.toBeInTheDocument();
  });

  it("labels every term-sheet input", () => {
    render(<Harness />);

    for (const label of [
      "Bond ID",
      "Face value",
      "Redemption",
      "Coupon rate",
      "Issue date",
      "Maturity date",
      "Day count",
      "Yield to maturity (%)",
      "Settlement date",
    ]) {
      expect(screen.getByLabelText(label)).toBeInTheDocument();
    }
  });

  it("swaps the pricing input when solving for yield", async () => {
    const user = userEvent.setup();
    render(<Harness />);

    await user.click(screen.getByRole("button", { name: "Price → Yield" }));

    expect(screen.getByLabelText("Clean price")).toBeInTheDocument();
    expect(screen.queryByLabelText("Yield to maturity")).not.toBeInTheDocument();
  });
});
