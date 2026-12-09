import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { Sentence } from "@/components/Sentence";
import type { FormState } from "@/lib/urlState";
import { defaultForm } from "@/lib/urlState";

function Harness() {
  const [form, setForm] = useState<FormState>(defaultForm);
  return (
    <Sentence
      form={form}
      mode="price"
      conventions={null}
      advancedOpen={false}
      onChange={(patch) => setForm((previous) => ({ ...previous, ...patch }))}
      onToggleAdvanced={() => {}}
    />
  );
}

describe("Sentence", () => {
  it("hides the coupon field and rewrites the sentence for a zero-coupon bond", async () => {
    const user = userEvent.setup();
    render(<Harness />);

    expect(screen.getByLabelText("Coupon rate in percent")).toBeInTheDocument();
    expect(screen.getByTestId("sentence").textContent).toContain("coupon bond");

    await user.selectOptions(screen.getByLabelText("Coupon frequency"), "0");

    expect(screen.queryByLabelText("Coupon rate in percent")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Redemption amount")).toBeInTheDocument();
    expect(screen.getByTestId("sentence").textContent).toContain("zero-coupon bond");
    expect(screen.getByTestId("sentence").textContent).toContain("redeemed at");
  });

  it("fills the form from a preset without pricing anything", async () => {
    const user = userEvent.setup();
    render(<Harness />);

    await user.click(screen.getByRole("button", { name: "Zero-coupon" }));

    expect(screen.queryByLabelText("Coupon rate in percent")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Coupon frequency")).toHaveValue("0");
    expect(screen.getByTestId("sentence").textContent).toContain("zero-coupon bond");
  });

  it("labels every inline input", () => {
    render(<Harness />);

    for (const label of [
      "Face value",
      "Coupon rate in percent",
      "Coupon frequency",
      "Issue date",
      "Maturity date",
      "Day-count convention",
      "Settlement date",
      "Yield in percent",
    ]) {
      expect(screen.getByLabelText(label)).toBeInTheDocument();
    }
  });
});
