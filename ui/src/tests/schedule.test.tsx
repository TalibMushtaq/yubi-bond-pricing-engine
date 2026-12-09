import { describe, expect, it } from "vitest";

import { guardCell, scheduleToCsv } from "@/components/ScheduleTable";
import type { Schedule } from "@/lib/schemas";

const SCHEDULE: Schedule = {
  bond_id: "GEC-2030-30E",
  settlement: "2025-06-16",
  day_count_used: "THIRTY_E_360",
  cash_flows: [
    {
      accrual_start: "2025-01-15",
      accrual_end: "2025-07-15",
      unadjusted_date: "2025-07-15",
      payment_date: "2025-07-15",
      amount: "3.2500",
      adjusted: false,
    },
    {
      accrual_start: "2025-07-15",
      accrual_end: "2026-01-15",
      unadjusted_date: "2026-01-15",
      payment_date: "2026-01-16",
      amount: "3.2500",
      adjusted: true,
    },
  ],
};

describe("schedule CSV export", () => {
  it("prefixes spreadsheet-dangerous cells", () => {
    expect(guardCell("=SUM(A1)")).toBe("'=SUM(A1)");
    expect(guardCell("+1")).toBe("'+1");
    expect(guardCell("-1")).toBe("'-1");
    expect(guardCell("@cmd")).toBe("'@cmd");
    expect(guardCell("\tcmd")).toBe("'\tcmd");
    expect(guardCell("2025-06-16")).toBe("2025-06-16");
  });

  it("quotes every cell and marks adjusted dates", () => {
    const csv = scheduleToCsv(SCHEDULE);
    const lines = csv.split("\n");

    expect(lines[0]).toBe(
      '"accrual_start","accrual_end","payment_date","amount","adjusted"',
    );
    expect(lines[1]).toBe('"2025-01-15","2025-07-15","2025-07-15","3.2500",""');
    expect(lines[2]).toBe(
      '"2025-07-15","2026-01-15","2026-01-16","3.2500","adjusted"',
    );
  });
});
