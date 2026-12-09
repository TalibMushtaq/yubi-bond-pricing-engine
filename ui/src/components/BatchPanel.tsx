"use client";

import { useRef, useState } from "react";

import { batchSchema } from "@/lib/schemas";
import type { Batch } from "@/lib/schemas";

const SAMPLE_CSV = [
  "bond_id,face,coupon_rate,frequency,issue_date,maturity_date,day_count,coupon_bdc,maturity_bdc,first_coupon_date,end_of_month,redemption,yield_rate",
  "GEC-2030-30E,100,0.065,2,2020-07-15,2030-07-15,THIRTY_E_360,FOLLOWING,PRECEDING,,false,100,0.071",
  "CORP-SEBI-2028,100,0.0825,2,2023-01-10,2028-01-10,ACT_ACT_SEBI,FOLLOWING,PRECEDING,,false,100,0.081",
  "ZERO-ACT365-2026,100,0,0,2024-03-01,2026-03-01,ACT_365F,FOLLOWING,PRECEDING,,false,100,0.0725",
].join("\n");

function downloadSample() {
  const blob = new Blob([SAMPLE_CSV], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "par-sample-batch.csv";
  anchor.click();
  URL.revokeObjectURL(url);
}

/** CSV batch upload with a totals bar and per-row error tinting. */
export function BatchPanel() {
  const [settlement, setSettlement] = useState("2025-06-16");
  const [batch, setBatch] = useState<Batch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  async function upload(file: File) {
    setBusy(true);
    setError(null);
    const body = new FormData();
    body.append("file", file);
    body.append("settlement", settlement);
    try {
      const response = await fetch("/api/engine/batch", { method: "POST", body });
      const payload: unknown = await response.json().catch(() => null);
      if (!response.ok) {
        const message =
          payload !== null &&
          typeof payload === "object" &&
          "error" in payload &&
          typeof (payload as { error?: { message?: unknown } }).error?.message === "string"
            ? (payload as { error: { message: string } }).error.message
            : "The batch could not be priced.";
        setError(message);
        return;
      }
      setBatch(batchSchema.parse(payload));
    } catch {
      setError("Can't reach the pricing engine. Retry");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="batch">
      <div className="batch-controls">
        <label className="batch-settlement">
          <span>Settlement</span>
          <input
            type="date"
            className="field-input"
            value={settlement}
            onChange={(event) => setSettlement(event.target.value)}
          />
        </label>
        <button type="button" className="quiet-button" onClick={downloadSample}>
          Download sample CSV
        </button>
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
            void upload(file);
          }
        }}
      >
        <p>Drop a CSV here, or choose a file.</p>
        <button
          type="button"
          className="primary-button"
          onClick={() => inputRef.current?.click()}
          disabled={busy}
        >
          {busy ? "Pricing…" : "Choose file"}
        </button>
        <input
          ref={inputRef}
          type="file"
          accept=".csv,text/csv"
          className="sr-only"
          aria-label="Batch CSV file"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) {
              void upload(file);
            }
          }}
        />
        <p className="dropzone-note">Up to 500 rows and 1 MB.</p>
      </div>

      {error !== null ? (
        <p className="banner" role="alert">
          {error}
        </p>
      ) : null}

      {batch !== null ? (
        <>
          <dl className="totals">
            <div>
              <dt>Rows</dt>
              <dd>{batch.totals.rows}</dd>
            </div>
            <div>
              <dt>Priced</dt>
              <dd>{batch.totals.ok}</dd>
            </div>
            <div>
              <dt>Errors</dt>
              <dd>{batch.totals.errors}</dd>
            </div>
            <div>
              <dt>Engine</dt>
              <dd>{batch.totals.engine_ms} ms</dd>
            </div>
          </dl>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Row</th>
                  <th scope="col">Bond</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="numeric">
                    Clean price
                  </th>
                  <th scope="col">Detail</th>
                </tr>
              </thead>
              <tbody>
                {batch.rows.map((row) => (
                  <tr key={row.index} className={row.ok ? undefined : "row-error"}>
                    <td>{row.index}</td>
                    <td>{row.bond_id ?? "—"}</td>
                    <td>{row.ok ? "Priced" : "Failed"}</td>
                    <td className="numeric">
                      {row.result === null ? "" : row.result.clean_price}
                    </td>
                    <td>{row.error === null ? "" : row.error.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
    </section>
  );
}
