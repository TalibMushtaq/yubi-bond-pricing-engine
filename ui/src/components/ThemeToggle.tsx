"use client";

import { useEffect, useState } from "react";

type Theme = "light" | "dark";

/** Follow the system theme until the reader picks one, then remember the choice. */
export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme | null>(null);

  useEffect(() => {
    const stored = window.localStorage.getItem("par-theme");
    const initial: Theme =
      stored === "light" || stored === "dark"
        ? stored
        : window.matchMedia("(prefers-color-scheme: dark)").matches
          ? "dark"
          : "light";
    setTheme(initial);
    if (stored === "light" || stored === "dark") {
      document.documentElement.dataset.theme = stored;
    }
  }, []);

  function toggle() {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.dataset.theme = next;
    window.localStorage.setItem("par-theme", next);
  }

  return (
    <button
      type="button"
      className="quiet-button"
      onClick={toggle}
      aria-label="Toggle colour theme"
    >
      {theme === "dark" ? "Light" : "Dark"}
    </button>
  );
}
