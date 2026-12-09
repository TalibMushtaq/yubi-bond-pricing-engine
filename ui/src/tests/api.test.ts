import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useEngine } from "@/lib/api";
import { priceSchema } from "@/lib/schemas";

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
});
