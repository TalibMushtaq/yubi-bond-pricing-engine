"use client";

import { useEffect, useState } from "react";

type Theme = "dark" | "light";

/** Dark by default; the toggle remembers an explicit light choice. */
export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>("dark");

  useEffect(() => {
    const stored = window.localStorage.getItem("basis-theme");
    if (stored === "light" || stored === "dark") {
      setTheme(stored);
      document.documentElement.dataset.theme = stored;
    }
  }, []);

  function toggle() {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.dataset.theme = next;
    window.localStorage.setItem("basis-theme", next);
  }

  return (
    <button
      type="button"
      className="nav-button"
      onClick={toggle}
      aria-label="Toggle colour theme"
    >
      {theme === "dark" ? "Light" : "Dark"}
    </button>
  );
}
