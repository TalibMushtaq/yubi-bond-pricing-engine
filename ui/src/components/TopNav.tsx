"use client";

import { ThemeToggle } from "./ThemeToggle";

export type Tab = "pricer" | "schedule" | "portfolio";

const TABS: { value: Tab; label: string }[] = [
  { value: "pricer", label: "Pricer" },
  { value: "schedule", label: "Schedule" },
  { value: "portfolio", label: "Portfolio & Compare" },
];

export type EngineHealth = "checking" | "online" | "offline";

type TopNavProps = {
  tab: Tab;
  onTab: (tab: Tab) => void;
  portfolioCount: number;
  health: EngineHealth;
  onImportCsv: () => void;
};

/** Brand, primary tabs, import shortcut, engine health and theme toggle. */
export function TopNav({
  tab,
  onTab,
  portfolioCount,
  health,
  onImportCsv,
}: TopNavProps) {
  return (
    <header className="topnav">
      <div className="topnav-inner">
        <div className="brand">
          <span className="brand-mark">basis</span>
          <span className="brand-sub">Fixed-Income Pricing Engine</span>
        </div>

        <nav className="tabs" aria-label="Workspace">
          {TABS.map((item) => (
            <button
              key={item.value}
              type="button"
              className="tab"
              aria-pressed={tab === item.value}
              onClick={() => onTab(item.value)}
            >
              {item.label}
              {item.value === "portfolio" && portfolioCount > 0 ? (
                <span className="tab-badge">{portfolioCount}</span>
              ) : null}
            </button>
          ))}
        </nav>

        <div className="nav-actions">
          <button type="button" className="nav-button" onClick={onImportCsv}>
            Import CSV
          </button>
          <span className={`health health-${health}`}>
            <span className="health-dot" aria-hidden="true" />
            {health === "online"
              ? "Engine Online"
              : health === "offline"
                ? "Engine Offline"
                : "Checking engine"}
          </span>
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
