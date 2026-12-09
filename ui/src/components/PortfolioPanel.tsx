"use client";

import { useRef, useState } from "react";

import { decimalToPercent, formatFixed } from "@/lib/format";
import { fetchSamplePortfolio, postBatchCsv, toEngineError } from "@/lib/api";
import type { Batch, BatchRow } from "@/lib/schemas";

import { PortfolioTable } from "./PortfolioTable";

type PortfolioPanelProps = {
  onLoad: (batch: Batch) => void;
  onOpenInPricer: (row: BatchRow) => void;
  selectedKeys: Set<string>;
  onToggleSelect: (row: BatchRow) => void;
};

function downloadText(text: string, filename: string) {
  const blob = new Blob([text], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

/** CSV intake, portfolio summary and the review table. */
export function PortfolioPanel({
  onLoad,
  onOpenInPricer,
  selectedKeys,
  onToggleSelect,
}: PortfolioPanelProps) {
  const [settlement, setSettlement] = useState("2025-06-16");
  const [includeRisk, setIncludeRisk] = useState(true);
  const [mode, setMode] = useState<"exact" | "fast">("exact");
  const [batch, setBatch] = useState<Batch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  async function upload(file: Blob, filename: string) {
    setBusy(true);
    setError(null);
    setStatus(`Pricing ${filename}…`);
    try {
      const parsed = await postBatchCsv(file, filename, {
        settlement,
        includeRisk,
        mode,
      });
      setBatch(parsed);
      onLoad(parsed);
      setStatus(
        `Priced ${parsed.totals.ok} of ${parsed.totals.rows} rows in ${parsed.totals.engine_ms} ms`,
      );
    } catch (caught: unknown) {
      setError(toEngineError(caught).message);
      setStatus("");
    } finally {
      setBusy(false);
    }
  }

  async function loadSample() {
    setBusy(true);
    setError(null);
    setStatus("Loading the sample portfolio…");
    try {
      const text = await fetchSamplePortfolio();
      await upload(new Blob([text], { type: "text/csv" }), "sample_portfolio.csv");
    } catch (caught: unknown) {
      setError(toEngineError(caught).message);
      setStatus("");
      setBusy(false);
    }
  }

  async function downloadSample() {
    try {
      downloadText(await fetchSamplePortfolio(), "par-sample-portfolio.csv");
    } catch (caught: unknown) {
      setError(toEngineError(caught).message);
    }
  }

  const totals = batch?.totals ?? null;

  return (
    <section className="portfolio">
      <div className="portfolio-controls">
        <label className="control">
          <span className="control-label">Settlement</span>
          <input
            type="date"
            className="input"
            value={settlement}
            onChange={(event) => setSettlement(event.target.value)}
          />
        </label>

        <label className="checkbox-row control">
          <input
            type="checkbox"
            className="checkbox"
            checked={includeRisk}
            onChange={(event) => setIncludeRisk(event.target.checked)}
          />
          <span>Include Risk Metrics</span>
        </label>

        <div className="control">
          <span className="control-label">Mode</span>
          <div className="segmented" role="group" aria-label="Pricing mode">
            <button
              type="button"
              aria-pressed={mode === "exact"}
              onClick={() => setMode("exact")}
            >
              Exact
            </button>
            <button
              type="button"
              aria-pressed={mode === "fast"}
              onClick={() => setMode("fast")}
            >
              Fast
            </button>
          </div>
        </div>
      </div>

      <div
        className={`dropzone${dragging ? " dropzone-active" : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          const file = event.dataTransfer.files[0];
          if (file) {
            void upload(file, file.name);
          }
        }}
      >
        <p className="dropzone-title">Drop a portfolio CSV here</p>
        <p className="dropzone-note">Up to 5000 rows and 5 MB. Bad rows are reported, not fatal.</p>
        <div className="dropzone-actions">
          <button
            type="button"
            className="primary-button"
            disabled={busy}
            onClick={() => inputRef.current?.click()}
          >
            {busy ? "Pricing…" : "Choose CSV"}
          </button>
          <button type="button" className="nav-button" disabled={busy} onClick={() => void loadSample()}>
            Load Sample Portfolio
          </button>
          <button type="button" className="nav-button" onClick={() => void downloadSample()}>
            Download Sample CSV
          </button>
        </div>
        <input
          ref={inputRef}
          type="file"
          accept=".csv,text/csv"
          className="sr-only"
          aria-label="Portfolio CSV file"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) {
              void upload(file, file.name);
            }
          }}
        />
      </div>

      {status !== "" ? (
        <p className="status-line" aria-live="polite">
          {status}
        </p>
      ) : null}
      {error !== null ? (
        <p className="banner" role="alert">
          {error}
        </p>
      ) : null}

      {totals !== null ? (
        <>
          <div className="summary-strip">
            <div className="summary-item">
              <p className="summary-label">Total rows</p>
              <p className="summary-value">{totals.rows}</p>
            </div>
            <div className="summary-item">
              <p className="summary-label">Priced OK</p>
              <p className="summary-value">{totals.ok}</p>
            </div>
            <div className="summary-item">
              <p className="summary-label">Errors</p>
              <p className={`summary-value${totals.errors > 0 ? " summary-danger" : ""}`}>
                {totals.errors}
              </p>
            </div>
            <div className="summary-item">
              <p className="summary-label">Avg clean price</p>
              <p className="summary-value">
                {totals.avg_clean_price === null
                  ? "—"
                  : formatFixed(totals.avg_clean_price, 4)}
              </p>
            </div>
            <div className="summary-item">
              <p className="summary-label">Avg yield</p>
              <p className="summary-value">
                {totals.avg_yield === null
                  ? "—"
                  : `${formatFixed(decimalToPercent(totals.avg_yield), 2)}%`}
              </p>
            </div>
            <div className="summary-item">
              <p className="summary-label">Discount / Par / Premium</p>
              <p className="summary-value">
                {totals.discount_count} / {totals.par_count} / {totals.premium_count}
              </p>
            </div>
            <div className="summary-item">
              <p className="summary-label">Engine time</p>
              <p className="summary-value">{totals.engine_ms} ms</p>
            </div>
          </div>

          <PortfolioTable
            rows={batch?.rows ?? []}
            selectedKeys={selectedKeys}
            onToggleSelect={onToggleSelect}
            onOpenInPricer={onOpenInPricer}
          />
        </>
      ) : (
        <p className="empty">
          Drop a CSV here, or choose a file.
        </p>
      )}
    </section>
  );
}
