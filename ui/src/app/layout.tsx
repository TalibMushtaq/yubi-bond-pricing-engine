import type { Metadata } from "next";
import type { ReactNode } from "react";

import "./globals.css";

export const metadata: Metadata = {
  title: "basis — bond pricing workbench",
  description:
    "Deterministic bond pricing, yield, risk and cash-flow workbench over an exact Decimal engine.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
