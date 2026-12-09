"use client";

import * as Popover from "@radix-ui/react-popover";
import { useState } from "react";

/** Expandable exact engine value with a copy action. */
export function ExactValue({ value, label }: { value: string; label: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard?.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <button
          type="button"
          className="exact-button"
          aria-label={`Show exact ${label}`}
        >
          Exact (40 dp)
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          className="exact-popover"
          sideOffset={6}
          collisionPadding={12}
        >
          <p className="exact-label">{label}, verbatim engine string</p>
          <code className="exact-code">{value}</code>
          <button type="button" className="exact-copy" onClick={copy}>
            {copied ? "Copied" : "Copy"}
          </button>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
