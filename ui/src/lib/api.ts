"use client";

import { useEffect, useState } from "react";
import type { z } from "zod";

import { decimalToPercent, isDecimalText, percentToDecimal } from "./format";
import { batchSchema, curveSchema, engineErrorSchema, riskSchema } from "./schemas";
import type { Batch, BondWire, Curve, ErrorDetail, Risk } from "./schemas";
import type { FormState } from "./urlState";

export type EngineState<T> = {
  data: T | null;
  error: ErrorDetail | null;
  pending: boolean;
};

export class EngineRequestError extends Error {
  readonly detail: ErrorDetail;

  constructor(detail: ErrorDetail) {
    super(detail.message);
    this.name = "EngineRequestError";
    this.detail = detail;
  }
}

const OFFLINE: ErrorDetail = {
  code: "offline",
  message: "Can't reach the pricing engine. Retry",
  field: null,
};

/** Turn any thrown value into the canonical error shape the banner renders. */
export function toEngineError(error: unknown): ErrorDetail {
  if (error instanceof EngineRequestError) {
    return error.detail;
  }
  return OFFLINE;
}

async function request<T>(
  path: string,
  schema: z.ZodType<T>,
  init: RequestInit,
): Promise<T> {
  const response = await fetch(`/api/engine/${path}`, init);
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const parsed = engineErrorSchema.safeParse(payload);
    throw new EngineRequestError(
      parsed.success ? parsed.data.error : OFFLINE,
    );
  }
  return schema.parse(payload);
}

export function postEngine<T>(
  path: string,
  schema: z.ZodType<T>,
  body: unknown,
  signal?: AbortSignal,
): Promise<T> {
  return request(path, schema, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
}

export function getEngine<T>(
  path: string,
  schema: z.ZodType<T>,
  signal?: AbortSignal,
): Promise<T> {
  return request(path, schema, { signal });
}

type UseEngineOptions<T> = {
  path: string;
  schema: z.ZodType<T>;
  body: unknown | null;
  enabled?: boolean;
  debounceMs?: number;
  nonce?: number;
};

/**
 * Fetch an engine endpoint, keeping the last good result when a newer request
 * fails so the workbench never blanks a figure.
 */
export function useEngine<T>({
  path,
  schema,
  body,
  enabled = true,
  debounceMs = 300,
  nonce = 0,
}: UseEngineOptions<T>): EngineState<T> {
  const [state, setState] = useState<EngineState<T>>({
    data: null,
    error: null,
    pending: false,
  });
  const key = body === null ? null : JSON.stringify(body);

  useEffect(() => {
    if (!enabled || key === null) {
      // The request that produced an error no longer applies (mode switch or
      // half-typed input), so drop the banner instead of leaving it stale.
      setState((previous) =>
        previous.error === null ? previous : { ...previous, error: null },
      );
      return;
    }
    const controller = new AbortController();
    let active = true;
    // A new request supersedes the previous failure; the banner returns only if
    // this attempt fails too.
    setState((previous) => ({ ...previous, error: null, pending: true }));

    const timer = setTimeout(() => {
      postEngine(path, schema, JSON.parse(key), controller.signal)
        .then((data) => {
          if (active) {
            setState({ data, error: null, pending: false });
          }
        })
        .catch((error: unknown) => {
          if (!active || (error instanceof DOMException && error.name === "AbortError")) {
            return;
          }
          setState((previous) => ({
            ...previous,
            error: toEngineError(error),
            pending: false,
          }));
        });
    }, debounceMs);

    return () => {
      active = false;
      controller.abort();
      clearTimeout(timer);
    };
  }, [path, schema, key, enabled, debounceMs, nonce]);

  return state;
}

/**
 * Build the wire bond object from the term-sheet form.
 *
 * A zero-coupon term sheet always posts an exact `"0"` coupon, even if the
 * hidden coupon field still holds the rate the user last typed; the engine
 * rejects any other value for frequency 0.
 */
export function bondFromForm(form: FormState): BondWire {
  const zeroCoupon = form.frequency === "0";
  return {
    bond_id: form.bondId.trim() === "" ? "BASIS-WORKBENCH" : form.bondId,
    face: form.face,
    coupon_rate: zeroCoupon ? "0" : percentToDecimal(form.couponPercent || "0"),
    frequency: Number(form.frequency),
    issue_date: form.issueDate,
    maturity_date: form.maturityDate,
    day_count: form.dayCount,
    coupon_bdc: form.couponBdc,
    maturity_bdc: form.maturityBdc,
    first_coupon_date: form.firstCouponDate.trim() === "" ? null : form.firstCouponDate,
    end_of_month: form.endOfMonth,
    redemption: form.redemption,
  };
}

function compounding(form: FormState): number | undefined {
  return form.compounding.trim() === "" ? undefined : Number(form.compounding);
}

export function priceBody(
  form: FormState,
  yieldDecimal?: string,
): Record<string, unknown> {
  return {
    bond: bondFromForm(form),
    settlement: form.settlement,
    yield: yieldDecimal ?? percentToDecimal(form.yieldPercent),
    compounding: compounding(form),
  };
}

export function yieldBody(form: FormState): Record<string, unknown> {
  return {
    bond: bondFromForm(form),
    settlement: form.settlement,
    clean_price: form.cleanPrice,
    compounding: compounding(form),
  };
}

export function riskBody(
  form: FormState,
  yieldDecimal?: string,
): Record<string, unknown> {
  return {
    bond: bondFromForm(form),
    settlement: form.settlement,
    yield: yieldDecimal ?? percentToDecimal(form.yieldPercent),
  };
}

export function scheduleBody(form: FormState): Record<string, unknown> {
  return { bond: bondFromForm(form), settlement: form.settlement };
}

export function curveBody(
  form: FormState,
  yieldDecimal?: string,
): Record<string, unknown> {
  return {
    bond: bondFromForm(form),
    settlement: form.settlement,
    yield: yieldDecimal ?? percentToDecimal(form.yieldPercent),
    compounding: compounding(form),
  };
}

/**
 * True when every field the current solve mode needs is a usable decimal.
 *
 * Mid-edit text such as "", "-" or "." must not reach the engine: the request
 * is paused instead, so a half-typed number never raises a 422 banner.
 */
export function pricerInputsReady(form: FormState): boolean {
  if (!isDecimalText(form.face) || !isDecimalText(form.couponPercent)) {
    return false;
  }
  if (form.settlement.trim() === "") {
    return false;
  }
  return form.mode === "yield"
    ? isDecimalText(form.cleanPrice)
    : isDecimalText(form.yieldPercent);
}

export type BatchOptions = {
  settlement: string;
  includeRisk: boolean;
  mode: "exact" | "fast";
};

/** Upload a CSV portfolio with the server-side risk and mode flags. */
export async function postBatchCsv(
  file: Blob,
  filename: string,
  options: BatchOptions,
): Promise<Batch> {
  const body = new FormData();
  body.append("file", file, filename);
  body.append("settlement", options.settlement);
  body.append("include_risk", String(options.includeRisk));
  body.append("mode", options.mode);

  const response = await fetch("/api/engine/batch", { method: "POST", body });
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const parsed = engineErrorSchema.safeParse(payload);
    throw new EngineRequestError(parsed.success ? parsed.data.error : OFFLINE);
  }
  return batchSchema.parse(payload);
}

/** Fetch the bundled sample portfolio as CSV text. */
export async function fetchSamplePortfolio(): Promise<string> {
  const response = await fetch("/api/engine/sample-portfolio");
  if (!response.ok) {
    throw new EngineRequestError(OFFLINE);
  }
  return response.text();
}

/** Fetch one price-yield curve for an arbitrary bond. */
export function postCurve(
  bond: BondWire,
  settlement: string,
  yieldDecimal: string,
): Promise<Curve> {
  return postEngine("curve", curveSchema, {
    bond,
    settlement,
    yield: yieldDecimal,
  });
}

/** Fetch risk measures for an arbitrary bond at one yield. */
export function postRisk(
  bond: BondWire,
  settlement: string,
  yieldDecimal: string,
): Promise<Risk> {
  return postEngine("risk", riskSchema, {
    bond,
    settlement,
    yield: yieldDecimal,
  });
}

export { decimalToPercent };
