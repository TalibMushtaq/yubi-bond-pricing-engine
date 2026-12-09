"use client";

import { useCallback, useEffect, useState } from "react";

import { Banner } from "@/components/Banner";
import { BatchPanel } from "@/components/BatchPanel";
import { Curve } from "@/components/Curve";
import { ModeSwitch } from "@/components/ModeSwitch";
import { ResultCard } from "@/components/ResultCard";
import { ScheduleTable } from "@/components/ScheduleTable";
import { Sentence } from "@/components/Sentence";
import { ThemeToggle } from "@/components/ThemeToggle";
import {
  curveBody,
  getEngine,
  priceBody,
  riskBody,
  scheduleBody,
  toEngineError,
  useEngine,
  yieldBody,
} from "@/lib/api";
import { decimalToPercent } from "@/lib/format";
import {
  conventionsSchema,
  curveSchema,
  priceSchema,
  riskSchema,
  scheduleSchema,
  yieldSchema,
} from "@/lib/schemas";
import type { Conventions, ErrorDetail } from "@/lib/schemas";
import { decodeState, defaultForm, encodeState } from "@/lib/urlState";
import type { FormState } from "@/lib/urlState";

export default function Page() {
  const [form, setForm] = useState<FormState>(defaultForm);
  const [hydrated, setHydrated] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [retry, setRetry] = useState(0);
  const [conventions, setConventions] = useState<Conventions | null>(null);
  const [conventionsError, setConventionsError] = useState<ErrorDetail | null>(null);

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

  const onChange = useCallback((patch: Partial<FormState>) => {
    setForm((previous) => ({ ...previous, ...patch }));
  }, []);

  const priceState = useEngine({
    path: "price",
    schema: priceSchema,
    body: form.mode === "price" ? priceBody(form) : null,
    nonce: retry,
  });
  const yieldState = useEngine({
    path: "yield",
    schema: yieldSchema,
    body: form.mode === "yield" ? yieldBody(form) : null,
    nonce: retry,
  });
  const riskState = useEngine({
    path: "risk",
    schema: riskSchema,
    body: form.mode === "risk" ? riskBody(form) : null,
    nonce: retry,
  });
  const scheduleState = useEngine({
    path: "schedule",
    schema: scheduleSchema,
    body: form.mode === "schedule" ? scheduleBody(form) : null,
    nonce: retry,
  });
  const curveState = useEngine({
    path: "curve",
    schema: curveSchema,
    body:
      form.mode === "price" || form.mode === "risk" ? curveBody(form) : null,
    nonce: retry,
  });

  const active =
    form.mode === "batch"
      ? null
      : {
          price: priceState,
          yield: yieldState,
          risk: riskState,
          schedule: scheduleState,
        }[form.mode];

  const error = active?.error ?? conventionsError;
  const stale = active !== null && active.error !== null && active.data !== null;

  const onCommit = useCallback(
    (yieldDecimal: string) => {
      onChange({ yieldPercent: decimalToPercent(yieldDecimal) });
    },
    [onChange],
  );

  return (
    <main className="page">
      <header className="masthead">
        <h1 className="wordmark">par</h1>
        <ThemeToggle />
      </header>

      <div className="mode-row">
        <ModeSwitch
          mode={form.mode}
          onChange={(mode) => onChange({ mode })}
        />
      </div>

      <Banner error={error} onRetry={() => setRetry((value) => value + 1)} />

      {form.mode === "batch" ? (
        <BatchPanel />
      ) : (
        <div className={`workbench${form.mode === "schedule" ? " stacked" : ""}`}>
          <section className="column">
            <Sentence
              form={form}
              mode={form.mode}
              conventions={conventions}
              advancedOpen={advancedOpen}
              onChange={onChange}
              onToggleAdvanced={() => setAdvancedOpen((value) => !value)}
            />
          </section>

          <aside className="column sticky">
            {form.mode === "schedule" ? (
              <ScheduleTable schedule={scheduleState.data} />
            ) : (
              <>
                <ResultCard
                  mode={form.mode}
                  price={priceState.data}
                  yieldResult={yieldState.data}
                  risk={riskState.data}
                  pending={active?.pending ?? false}
                  stale={stale}
                />
                {form.mode !== "yield" && curveState.data !== null ? (
                  <Curve
                    curve={curveState.data}
                    large={form.mode === "risk"}
                    onCommit={onCommit}
                  />
                ) : null}
              </>
            )}
          </aside>
        </div>
      )}

      <footer className="footer">
        Prices per 100 face. Every decimal is the engine&apos;s exact string.
      </footer>
    </main>
  );
}
