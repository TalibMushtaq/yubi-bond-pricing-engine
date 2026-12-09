import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { bondFromForm, pricerInputsReady, useEngine } from "@/lib/api";
import { priceSchema } from "@/lib/schemas";
import { defaultForm } from "@/lib/urlState";
import type { FormState } from "@/lib/urlState";

const OK_PAYLOAD = {
  bond_id: "GEC-2030-30E",
  settlement: "2025-06-16",
  yield: "0.071",
  clean_price: "97.4701887461",
  accrued_interest: "2.7263888889",
  dirty_price: "100.1965776350",
  day_count_used: "THIRTY_E_360",
  compounding: 2,
};

function jsonResponse(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("useEngine", () => {
  it("keeps the last good result when a later request fails", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(OK_PAYLOAD))
      .mockRejectedValueOnce(new TypeError("offline"));
    vi.stubGlobal("fetch", fetchMock);

    const { result, rerender } = renderHook(
      ({ body }: { body: { value: number } }) =>
        useEngine({ path: "price", schema: priceSchema, body, debounceMs: 0 }),
      { initialProps: { body: { value: 1 } } },
    );

    await waitFor(() => expect(result.current.data).not.toBeNull());
    expect(result.current.error).toBeNull();

    rerender({ body: { value: 2 } });

    await waitFor(() => expect(result.current.error).not.toBeNull());
    expect(result.current.data?.clean_price).toBe("97.4701887461");
    expect(result.current.error?.code).toBe("offline");
    expect(result.current.error?.message).toBe("Can't reach the pricing engine. Retry");
  });

  it("surfaces the canonical engine error envelope", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            error: {
              code: "invalid_term_sheet",
              message: "Maturity must be after the issue date.",
              field: "bond.maturity_date",
            },
          },
          422,
        ),
      ),
    );

    const { result } = renderHook(() =>
      useEngine({ path: "price", schema: priceSchema, body: { value: 1 }, debounceMs: 0 }),
    );

    await waitFor(() => expect(result.current.error).not.toBeNull());
    expect(result.current.error).toEqual({
      code: "invalid_term_sheet",
      message: "Maturity must be after the issue date.",
      field: "bond.maturity_date",
    });
    expect(result.current.data).toBeNull();
  });

  it("does not call the engine when disabled", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() =>
      useEngine({ path: "price", schema: priceSchema, body: null, debounceMs: 0 }),
    );

    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(fetchMock).not.toHaveBeenCalled();
    expect(result.current.pending).toBe(false);
  });

  it("clears a stale error when the body becomes null", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            error: {
              code: "invalid_term_sheet",
              message: "clean_price: invalid",
              field: "clean_price",
            },
          },
          422,
        ),
      ),
    );

    const { result, rerender } = renderHook(
      ({ body }: { body: { value: number } | null }) =>
        useEngine({ path: "yield", schema: priceSchema, body, debounceMs: 0 }),
      { initialProps: { body: { value: 1 } as { value: number } | null } },
    );

    await waitFor(() => expect(result.current.error).not.toBeNull());

    rerender({ body: null });

    await waitFor(() => expect(result.current.error).toBeNull());
  });
});

describe("pricerInputsReady", () => {
  function form(overrides: Partial<FormState>): FormState {
    return { ...defaultForm, ...overrides };
  }

  it("accepts the default price-mode form", () => {
    expect(pricerInputsReady(form({}))).toBe(true);
  });

  it("pauses when the active input is empty or mid-edit", () => {
    for (const draft of ["", "-", ".", "-."]) {
      expect(pricerInputsReady(form({ yieldPercent: draft }))).toBe(false);
      expect(
        pricerInputsReady(form({ mode: "yield", cleanPrice: draft })),
      ).toBe(false);
    }
  });

  it("ignores the inactive mode's input", () => {
    expect(pricerInputsReady(form({ cleanPrice: "" }))).toBe(true);
    expect(pricerInputsReady(form({ mode: "yield", yieldPercent: "" }))).toBe(
      true,
    );
  });

  it("pauses when bond terms are missing", () => {
    expect(pricerInputsReady(form({ face: "" }))).toBe(false);
    expect(pricerInputsReady(form({ couponPercent: "" }))).toBe(false);
    expect(pricerInputsReady(form({ settlement: "" }))).toBe(false);
  });
});

describe("bondFromForm", () => {
  it("sends an exact zero coupon when frequency is 0", () => {
    const bond = bondFromForm({
      ...defaultForm,
      frequency: "0",
      couponPercent: "6.5",
    });

    expect(bond.coupon_rate).toBe("0");
    expect(bond.frequency).toBe(0);
  });

  it("keeps the percent conversion for coupon-bearing bonds", () => {
    expect(
      bondFromForm({ ...defaultForm, frequency: "2", couponPercent: "6.5" })
        .coupon_rate,
    ).toBe("0.065");
  });
});
