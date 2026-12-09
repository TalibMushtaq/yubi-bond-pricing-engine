/** Form state and its lossless query-string encoding. */

/** The pricer solves either a price from a yield or a yield from a price. */
export type Mode = "price" | "yield";

export type FormState = {
  mode: Mode;
  bondId: string;
  face: string;
  couponPercent: string;
  frequency: string;
  issueDate: string;
  maturityDate: string;
  dayCount: string;
  settlement: string;
  yieldPercent: string;
  cleanPrice: string;
  couponBdc: string;
  maturityBdc: string;
  endOfMonth: boolean;
  firstCouponDate: string;
  redemption: string;
  redemptionPinned: boolean;
  compounding: string;
};

export const defaultForm: FormState = {
  mode: "price",
  bondId: "BASIS-WORKBENCH",
  face: "100",
  couponPercent: "6.5",
  frequency: "2",
  issueDate: "2020-07-15",
  maturityDate: "2030-07-15",
  dayCount: "THIRTY_E_360",
  settlement: "2025-06-16",
  yieldPercent: "7.1",
  cleanPrice: "97.4701887461",
  couponBdc: "FOLLOWING",
  maturityBdc: "PRECEDING",
  endOfMonth: false,
  firstCouponDate: "",
  redemption: "100",
  redemptionPinned: false,
  compounding: "",
};

const TEXT_KEYS = [
  "bondId",
  "face",
  "couponPercent",
  "frequency",
  "issueDate",
  "maturityDate",
  "dayCount",
  "settlement",
  "yieldPercent",
  "cleanPrice",
  "couponBdc",
  "maturityBdc",
  "firstCouponDate",
  "redemption",
  "compounding",
] as const;

function isMode(value: string | null): value is Mode {
  return value === "price" || value === "yield";
}

/** Encode the full form, including defaults, so a shared link is exact. */
export function encodeState(state: FormState): string {
  const params = new URLSearchParams();
  params.set("mode", state.mode);
  for (const key of TEXT_KEYS) {
    params.set(key, state[key]);
  }
  params.set("endOfMonth", state.endOfMonth ? "1" : "0");
  params.set("redemptionPinned", state.redemptionPinned ? "1" : "0");
  return params.toString();
}

/** Decode a query string, falling back to defaults for anything missing. */
export function decodeState(query: string): FormState {
  const params = new URLSearchParams(query.startsWith("?") ? query.slice(1) : query);
  const mode = params.get("mode");
  const state: FormState = { ...defaultForm, mode: isMode(mode) ? mode : defaultForm.mode };
  for (const key of TEXT_KEYS) {
    const value = params.get(key);
    if (value !== null) {
      state[key] = value;
    }
  }
  const endOfMonth = params.get("endOfMonth");
  if (endOfMonth !== null) {
    state.endOfMonth = endOfMonth === "1" || endOfMonth === "true";
  }
  const pinned = params.get("redemptionPinned");
  if (pinned !== null) {
    state.redemptionPinned = pinned === "1" || pinned === "true";
  }
  return state;
}
