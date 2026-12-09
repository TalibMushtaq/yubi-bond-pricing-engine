import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import Page from "@/app/page";

/**
 * Pricer-mode regressions.
 *
 * The banner used to outlive the request that produced it: an empty
 * `clean_price` in Yield mode fired `/yield`, got a 422, and the red error
 * stayed on screen after switching back to Price mode.
 */

const CONVENTIONS = {
  day_counts: [{ value: "THIRTY_E_360", summary: "30E/360" }],
  business_day_conventions: [{ value: "FOLLOWING", summary: "Following" }],
  frequencies: [{ value: 2, label: "Semi-annual", summary: "Twice a year" }],
  instrument_defaults: {},
};

const PRICE = {
  bond_id: "BASIS-WORKBENCH",
  settlement: "2025-06-16",
  yield: "0.071",
  clean_price: "97.4701887461",
  accrued_interest: "2.7263888889",
  dirty_price: "100.1965776350",
  day_count_used: "THIRTY_E_360",
  compounding: 2,
};

const RISK = {
  bond_id: "BASIS-WORKBENCH",
  settlement: "2025-06-16",
  yield: "0.071",
  macaulay_duration: "4.2788",
  modified_duration: "4.1321",
  convexity: "21.1635",
  dv01: "0.0414",
  yield_elasticity: "-0.2934",
  day_count_used: "THIRTY_E_360",
};

const CURVE = {
  bond_id: "BASIS-WORKBENCH",
  settlement: "2025-06-16",
  points: [
    { yield: "0.071", price: "97.4701" },
    { yield: "0.072", price: "97.1300" },
  ],
  anchor: { yield: "0.071", price: "97.4701" },
  tangent: {
    yield_start: "0.071",
    price_start: "97.4701",
    yield_end: "0.072",
    price_end: "97.1300",
    slope: "-340.1",
  },
  par_yield: null,
  day_count_used: "THIRTY_E_360",
};

const YIELD_ERROR = {
  error: {
    code: "invalid_term_sheet",
    message: "bond.clean_price: Input should be a valid decimal",
    field: "bond.clean_price",
  },
};

type Call = { url: string; body: Record<string, unknown> | null };

function jsonResponse(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

let calls: Call[] = [];

function installFetch() {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const body =
        typeof init?.body === "string"
          ? (JSON.parse(init.body) as Record<string, unknown>)
          : null;
      calls.push({ url, body });
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok", version: "0.1.0" });
      }
      if (url.endsWith("/conventions")) {
        return jsonResponse(CONVENTIONS);
      }
      if (url.endsWith("/price")) {
        return jsonResponse(PRICE);
      }
      if (url.endsWith("/risk")) {
        return jsonResponse(RISK);
      }
      if (url.endsWith("/curve")) {
        return jsonResponse(CURVE);
      }
      if (url.endsWith("/yield")) {
        return jsonResponse(YIELD_ERROR, 422);
      }
      return jsonResponse({}, 404);
    }),
  );
}

function callsTo(suffix: string): Call[] {
  return calls.filter((call) => call.url.endsWith(suffix));
}

function lastPriceCoupon(): unknown {
  const priceCalls = callsTo("/price");
  const bond = priceCalls[priceCalls.length - 1]?.body?.bond as
    | Record<string, unknown>
    | undefined;
  return bond?.coupon_rate;
}

beforeEach(() => {
  // The page writes its form into the query string; a previous test must not
  // leak a mid-edit value into the next one.
  window.history.replaceState(null, "", "/");
  installFetch();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("pricer request routing", () => {
  it("never posts to /yield while solving for price", async () => {
    render(<Page />);

    await waitFor(() => expect(callsTo("/price").length).toBeGreaterThan(0));

    expect(callsTo("/yield")).toHaveLength(0);
  });

  it("pauses instead of sending a mid-edit yield", async () => {
    const user = userEvent.setup();
    render(<Page />);

    await waitFor(() => expect(callsTo("/price").length).toBeGreaterThan(0));
    const before = callsTo("/price").length;

    const yieldField = screen.getByLabelText("Yield to maturity (%)");
    await user.clear(yieldField);
    await user.type(yieldField, "-");

    await new Promise((resolve) => setTimeout(resolve, 500));

    expect(callsTo("/price")).toHaveLength(before);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("sends coupon_rate 0 when the bond is switched to zero-coupon", async () => {
    const user = userEvent.setup();
    render(<Page />);

    await waitFor(() => expect(callsTo("/price").length).toBeGreaterThan(0));
    expect(lastPriceCoupon()).toBe("0.065");

    const frequency = screen.getByRole("group", { name: "Coupon frequency" });
    await user.click(within(frequency).getByRole("button", { name: /None/ }));

    await waitFor(() => expect(lastPriceCoupon()).toBe("0"));

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText(/zero-coupon bonds must have coupon_rate 0/)).toBeNull();

    // Switching back restores the coupon the user had before the detour.
    await user.click(within(frequency).getByRole("button", { name: /Semi/ }));
    await waitFor(() => expect(lastPriceCoupon()).toBe("0.065"));
  });

  it("clears the banner when an empty clean price is abandoned for price mode", async () => {
    const user = userEvent.setup();
    render(<Page />);

    await waitFor(() => expect(callsTo("/price").length).toBeGreaterThan(0));

    await user.click(screen.getByRole("button", { name: "Price → Yield" }));

    // The prefilled clean price reaches /yield, which fails: that is the error
    // the old build left on screen.
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(
      /Input should be a valid decimal/,
    ));

    await user.clear(screen.getByLabelText("Clean price"));

    await waitFor(() => {
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: "Yield → Price" }));

    await waitFor(() => expect(callsTo("/price").length).toBeGreaterThan(1));

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(
      callsTo("/yield").every(
        (call) => typeof call.body?.clean_price === "string" && call.body.clean_price !== "",
      ),
    ).toBe(true);
  });
});
