"use client";

import type { Schedule } from "@/lib/schemas";

const RISKY_PREFIX = /^[=+\-@\t\r]/;

/** Prefix spreadsheet-dangerous cells so Excel cannot execute them. */
export function guardCell(value: string): string {
  return RISKY_PREFIX.test(value) ? `'${value}` : value;
}

/** Build the downloadable CSV, quoting every cell. */
export function scheduleToCsv(schedule: Schedule): string {
  const header = [
    "accrual_start",
    "accrual_end",
    "payment_date",
    "amount",
    "adjusted",
  ];
  const rows = schedule.cash_flows.map((flow) => [
    flow.accrual_start,
    flow.accrual_end,
    flow.payment_date,
    flow.amount,
    flow.adjusted ? "adjusted" : "",
  ]);
  return [header, ...rows]
    .map((row) =>
      row
        .map((cell) => `"${guardCell(cell).replace(/"/g, '""')}"`)
        .join(","),
    )
    .join("\n");
}

function download(schedule: Schedule) {
  const blob = new Blob([scheduleToCsv(schedule)], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `schedule-${schedule.bond_id}.csv`;
  anchor.click();
  URL.revokeObjectURL(url);
}

/** Full-width monospace schedule with an adjusted-date marker. */
export function ScheduleTable({ schedule }: { schedule: Schedule | null }) {
  if (schedule === null) {
    return (
      <section className="card">
        <p className="empty">Describe a bond to see its cash flows.</p>
      </section>
    );
  }

  return (
    <section className="schedule">
      <div className="schedule-head">
        <h2 className="schedule-title">Cash flows</h2>
        <button type="button" className="quiet-button" onClick={() => download(schedule)}>
          Download CSV
        </button>
      </div>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Accrual start</th>
              <th scope="col">Accrual end</th>
              <th scope="col">Payment date</th>
              <th scope="col" className="numeric">
                Amount
              </th>
              <th scope="col">Adjusted</th>
            </tr>
          </thead>
          <tbody>
            {schedule.cash_flows.map((flow) => (
              <tr key={`${flow.accrual_start}-${flow.payment_date}`}>
                <td>{flow.accrual_start}</td>
                <td>{flow.accrual_end}</td>
                <td>{flow.payment_date}</td>
                <td className="numeric">{flow.amount}</td>
                <td>
                  {flow.adjusted ? (
                    <span className="adjusted-dot" aria-label="Payment date adjusted" />
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
