"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Banner } from "@/components/Banner";
import { ComparePanel } from "@/components/ComparePanel";
import { Curve } from "@/components/Curve";
import { KpiStrip } from "@/components/KpiStrip";
import { PortfolioPanel } from "@/components/PortfolioPanel";
import { RiskStrip } from "@/components/RiskStrip";
import { ScheduleTable } from "@/components/ScheduleTable";
import { TermSheetForm } from "@/components/TermSheetForm";
import { TopNav } from "@/components/TopNav";
import type { EngineHealth, Tab } from "@/components/TopNav";
import {
  bondFromForm,
  curveBody,
  getEngine,
  priceBody,
  pricerInputsReady,
  riskBody,
  scheduleBody,
  toEngineError,
  useEngine,
  yieldBody,
} from "@/lib/api";
import { decimalToPercent, percentToDecimal } from "@/lib/format";
import { rowToFormPatch, selectedFromRow } from "@/lib/portfolio";
import type { SelectedBond } from "@/lib/portfolio";
import {
  conventionsSchema,
  curveSchema,
  priceSchema,
  riskSchema,
  scheduleSchema,
  yieldSchema,
} from "@/lib/schemas";
import type { Batch, BatchRow, Conventions, ErrorDetail } from "@/lib/schemas";
import { decodeState, defaultForm, encodeState } from "@/lib/urlState";
import type { FormState } from "@/lib/urlState";

const MAX_SELECTION = 5;

export default function Page() {
  const [tab, setTab] = useState<Tab>("pricer");
  const [form, setForm] = useState<FormState>(defaultForm);
  const [hydrated, setHydrated] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [retry, setRetry] = useState(0);
  const [conventions, setConventions] = useState<Conventions | null>(null);
  const [conventionsError, setConventionsError] = useState<ErrorDetail | null>(null);
  const [portfolio, setPortfolio] = useState<Batch | null>(null);
  const [selection, setSelection] = useState<SelectedBond[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);
  const [selectionNote, setSelectionNote] = useState<string | null>(null);
  const [health, setHealth] = useState<EngineHealth>("checking");
  // Zero-coupon hides the coupon field; keep the last real rate so switching
  // back to 1/2/4/12 does not leave the bond at 0%.
  const lastCouponPercent = useRef<string>("");

  useEffect(() => {
    setForm(decodeState(window.location.search));
    setHydrated(true);
  }, []);

  useEffect(() => {
    if (hydrated) {
      window.history.replaceState(null, "", `?${encodeState(form)}`);
    }
  }, [form, hydrated]);

  useEffect(() => {
    const controller = new AbortController();
    getEngine("conventions", conventionsSchema, controller.signal)
      .then((data) => {
        setConventions(data);
        setConventionsError(null);
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException) {
          return;
        }
        setConventionsError(toEngineError(error));
      });
    return () => controller.abort();
  }, [retry]);

  useEffect(() => {
    let active = true;
    async function check() {
      try {
        const response = await fetch("/api/engine/health");
        if (active) {
          setHealth(response.ok ? "online" : "offline");
        }
      } catch {
        if (active) {
          setHealth("offline");
        }
      }
    }
    void check();
    const timer = setInterval(() => void check(), 30_000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  const onTab = useCallback((next: Tab) => {
    setTab(next);
    if (next !== "portfolio") {
      setCompareOpen(false);
    }
  }, []);

  // Pause the whole pricer while a required field is empty or mid-edit.
  const inputsReady = pricerInputsReady(form);

  const yieldState = useEngine({
    path: "yield",
    schema: yieldSchema,
    body:
      tab === "pricer" && form.mode === "yield" && inputsReady
        ? yieldBody(form)
        : null,
    nonce: retry,
  });
  const solvedYield = yieldState.data?.yield ?? null;
  const activeYield =
    form.mode === "yield" ? solvedYield : percentToDecimal(form.yieldPercent);

  const priceState = useEngine({
    path: "price",
    schema: priceSchema,
    body:
      tab === "pricer" && inputsReady && activeYield !== null
        ? priceBody(form, activeYield)
        : null,
    nonce: retry,
  });
  const riskState = useEngine({
    path: "risk",
    schema: riskSchema,
    body:
      tab === "pricer" && inputsReady && activeYield !== null
        ? riskBody(form, activeYield)
        : null,
    nonce: retry,
  });
  const curveState = useEngine({
    path: "curve",
    schema: curveSchema,
    body:
      tab === "pricer" && inputsReady && activeYield !== null
        ? curveBody(form, activeYield)
        : null,
    nonce: retry,
  });
  const scheduleState = useEngine({
    path: "schedule",
    schema: scheduleSchema,
    body: tab === "schedule" ? scheduleBody(form) : null,
    nonce: retry,
  });

  const onChange = useCallback(
    (patch: Partial<FormState>) => {
      setForm((previous) => {
        const next = { ...previous, ...patch };

        // Frequency 0 means zero-coupon: the engine requires an exact 0 coupon.
        if (patch.frequency !== undefined && patch.frequency !== previous.frequency) {
          if (next.frequency === "0") {
            if (previous.frequency !== "0" && previous.couponPercent !== "0") {
              lastCouponPercent.current = previous.couponPercent;
            }
            next.couponPercent = "0";
          } else if (previous.frequency === "0") {
            next.couponPercent =
              lastCouponPercent.current === ""
                ? next.couponPercent
                : lastCouponPercent.current;
          }
        }

        if (patch.mode !== undefined && patch.mode !== previous.mode) {
          // Carry the last solved figure across so the new mode has an input.
          if (next.mode === "yield" && next.cleanPrice.trim() === "") {
            const last = priceState.data?.clean_price;
            if (last !== undefined) {
              next.cleanPrice = last;
            }
          }
          if (next.mode === "price" && next.yieldPercent.trim() === "") {
            const last = solvedYield ?? priceState.data?.yield;
            if (last !== undefined) {
              next.yieldPercent = decimalToPercent(last);
            }
          }
        }
        return next;
      });
    },
    [priceState.data, solvedYield],
  );

  const pricerError =
    yieldState.error ??
    priceState.error ??
    riskState.error ??
    curveState.error ??
    conventionsError;
  const pricerPending =
    yieldState.pending ||
    priceState.pending ||
    riskState.pending ||
    curveState.pending;

  const redemptionMatchesFace = form.redemption.trim() === form.face.trim();
  const curveReference = {
    value: redemptionMatchesFace ? form.face : form.redemption,
    label: redemptionMatchesFace
      ? `Par ${form.face}`
      : `Redemption ${form.redemption}`,
  };

  const selectedKeys = useMemo(
    () => new Set(selection.map((item) => item.key)),
    [selection],
  );

  function addSelection(entry: SelectedBond) {
    if (selection.some((item) => item.key === entry.key)) {
      setSelectionNote(null);
      return;
    }
    if (selection.length >= MAX_SELECTION) {
      setSelectionNote(`Compare up to ${MAX_SELECTION} bonds at a time.`);
      return;
    }
    setSelectionNote(null);
    setSelection([...selection, entry]);
  }

  function removeSelection(key: string) {
    const next = selection.filter((item) => item.key !== key);
    setSelection(next);
    if (next.length < 2) {
      setCompareOpen(false);
    }
  }

  function toggleRow(row: BatchRow) {
    const entry = selectedFromRow(row);
    if (entry === null) {
      return;
    }
    if (selection.some((item) => item.key === entry.key)) {
      removeSelection(entry.key);
    } else {
      addSelection(entry);
    }
  }

  function pinCurrent() {
    const bond = bondFromForm(form);
    addSelection({
      key: `${bond.bond_id}:${form.settlement}`,
      label: bond.bond_id,
      bond,
      settlement: form.settlement,
      yield: activeYield ?? percentToDecimal(form.yieldPercent),
      cleanPrice: priceState.data?.clean_price ?? null,
      dirtyPrice: priceState.data?.dirty_price ?? null,
      accrued: priceState.data?.accrued_interest ?? null,
      risk: {
        modified_duration: riskState.data?.modified_duration ?? null,
        convexity: riskState.data?.convexity ?? null,
        dv01: riskState.data?.dv01 ?? null,
      },
    });
  }

  function openInPricer(row: BatchRow) {
    const patch = rowToFormPatch(row);
    if (patch === null) {
      return;
    }
    onChange(patch);
    setTab("pricer");
    setCompareOpen(false);
  }

  const termSheet = (
    <section className="panel term-panel">
      <TermSheetForm
        form={form}
        conventions={conventions}
        advancedOpen={advancedOpen}
        onChange={onChange}
        onToggleAdvanced={() => setAdvancedOpen((value) => !value)}
      />
    </section>
  );

  return (
    <>
      <TopNav
        tab={tab}
        onTab={onTab}
        portfolioCount={portfolio?.rows.length ?? 0}
        health={health}
        onImportCsv={() => onTab("portfolio")}
      />

      <main className="shell">
        {compareOpen ? (
          <ComparePanel
            selection={selection}
            onRemove={removeSelection}
            onClose={() => setCompareOpen(false)}
          />
        ) : tab === "pricer" ? (
          <>
            <Banner
              error={pricerError}
              onRetry={() => setRetry((value) => value + 1)}
            />
            <div className="pricer-grid">
              {termSheet}
              <section className="analytics">
                <div className="analytics-head">
                  <div>
                    <h2 className="panel-title">Live analytics</h2>
                    <p className="panel-sub">
                      {form.mode === "yield"
                        ? "Yield solved from the clean price."
                        : "Price from the yield to maturity."}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="nav-button"
                    onClick={pinCurrent}
                    disabled={selection.length >= MAX_SELECTION}
                  >
                    Pin to Compare
                  </button>
                </div>
                <KpiStrip
                  price={priceState.data}
                  face={form.face}
                  yieldValue={activeYield}
                  yieldSolved={form.mode === "yield" && solvedYield !== null}
                  yieldError={
                    form.mode === "yield"
                      ? (yieldState.error?.message ?? null)
                      : null
                  }
                  pending={pricerPending}
                />
                <RiskStrip risk={riskState.data} face={form.face} />
                {curveState.data !== null ? (
                  <div className="panel curve-panel">
                    <Curve
                      curve={curveState.data}
                      reference={curveReference}
                      onCommit={(yieldDecimal) =>
                        onChange({
                          yieldPercent: decimalToPercent(yieldDecimal),
                          mode: "price",
                        })
                      }
                    />
                  </div>
                ) : (
                  <div className="panel empty-panel">
                    <p className="empty">Curve unavailable.</p>
                  </div>
                )}
              </section>
            </div>
          </>
        ) : tab === "schedule" ? (
          <>
            <Banner
              error={scheduleState.error ?? conventionsError}
              onRetry={() => setRetry((value) => value + 1)}
            />
            <div className="schedule-layout">
              {termSheet}
              <section className="schedule-panel">
                <ScheduleTable schedule={scheduleState.data} />
              </section>
            </div>
          </>
        ) : (
          <PortfolioPanel
            onLoad={setPortfolio}
            onOpenInPricer={openInPricer}
            selectedKeys={selectedKeys}
            onToggleSelect={toggleRow}
          />
        )}
      </main>

      {selection.length > 0 && !compareOpen ? (
        <div className="selection-bar" role="status">
          <span className="selection-count">
            {selection.length} bond{selection.length === 1 ? "" : "s"} selected
          </span>
          {selectionNote !== null ? (
            <span className="selection-note">{selectionNote}</span>
          ) : null}
          <button
            type="button"
            className="primary-button"
            disabled={selection.length < 2}
            onClick={() => setCompareOpen(true)}
          >
            Compare
          </button>
          <button
            type="button"
            className="nav-button"
            onClick={() => {
              setSelection([]);
              setSelectionNote(null);
            }}
          >
            Clear
          </button>
        </div>
      ) : null}
    </>
  );
}
