import { z } from "zod";

/** Every money or rate value on the wire is text, never a JSON number. */
export const decimalText = z.string().min(1).max(60);

export const errorDetailSchema = z.object({
  code: z.string(),
  message: z.string(),
  field: z.string().nullable(),
});

export const engineErrorSchema = z.object({ error: errorDetailSchema });

export const priceSchema = z.object({
  bond_id: z.string(),
  settlement: z.string(),
  yield: decimalText,
  clean_price: decimalText,
  accrued_interest: decimalText,
  dirty_price: decimalText,
  day_count_used: z.string(),
  compounding: z.number().int(),
});

export const yieldSchema = z.object({
  bond_id: z.string(),
  settlement: z.string(),
  clean_price: decimalText,
  yield: decimalText,
  day_count_used: z.string(),
});

export const riskSchema = z.object({
  bond_id: z.string(),
  settlement: z.string(),
  yield: decimalText,
  macaulay_duration: decimalText,
  modified_duration: decimalText,
  convexity: decimalText,
  dv01: decimalText,
  yield_elasticity: decimalText,
  day_count_used: z.string(),
});

export const scheduleFlowSchema = z.object({
  accrual_start: z.string(),
  accrual_end: z.string(),
  unadjusted_date: z.string(),
  payment_date: z.string(),
  amount: decimalText,
  adjusted: z.boolean(),
});

export const scheduleSchema = z.object({
  bond_id: z.string(),
  settlement: z.string(),
  cash_flows: z.array(scheduleFlowSchema),
  day_count_used: z.string(),
});

export const curvePointSchema = z.object({
  yield: decimalText,
  price: decimalText,
});

export const curveSchema = z.object({
  bond_id: z.string(),
  settlement: z.string(),
  points: z.array(curvePointSchema),
  anchor: curvePointSchema,
  tangent: z.object({
    yield_start: decimalText,
    price_start: decimalText,
    yield_end: decimalText,
    price_end: decimalText,
    slope: decimalText,
  }),
  par_yield: decimalText.nullable(),
  day_count_used: z.string(),
});

export const batchRowSchema = z
  .object({
    index: z.number().int(),
    bond_id: z.string().nullable(),
    ok: z.boolean(),
    result: priceSchema.nullable(),
    error: errorDetailSchema.nullable(),
  })
  .superRefine((row, context) => {
    if (!row.ok && row.error === null) {
      context.addIssue({
        code: "custom",
        path: ["error"],
        message: "A failed row must carry an error.",
      });
    }
    if (row.ok && row.result === null) {
      context.addIssue({
        code: "custom",
        path: ["result"],
        message: "A priced row must carry a result.",
      });
    }
  });

export const batchSchema = z.object({
  rows: z.array(batchRowSchema),
  totals: z.object({
    rows: z.number().int(),
    ok: z.number().int(),
    errors: z.number().int(),
    engine_ms: decimalText,
  }),
});

export const conventionOptionSchema = z.object({
  value: z.string(),
  summary: z.string(),
});

export const conventionsSchema = z.object({
  day_counts: z.array(conventionOptionSchema),
  business_day_conventions: z.array(conventionOptionSchema),
  frequencies: z.array(
    z.object({
      value: z.number().int(),
      label: z.string(),
      summary: z.string(),
    }),
  ),
  instrument_defaults: z.record(
    z.string(),
    z.object({
      day_count: z.string(),
      frequency: z.number().int(),
      coupon_bdc: z.string(),
      maturity_bdc: z.string(),
      summary: z.string(),
    }),
  ),
});

export type Price = z.infer<typeof priceSchema>;
export type YieldResult = z.infer<typeof yieldSchema>;
export type Risk = z.infer<typeof riskSchema>;
export type Schedule = z.infer<typeof scheduleSchema>;
export type Curve = z.infer<typeof curveSchema>;
export type Batch = z.infer<typeof batchSchema>;
export type Conventions = z.infer<typeof conventionsSchema>;
export type ErrorDetail = z.infer<typeof errorDetailSchema>;
