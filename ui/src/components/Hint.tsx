"use client";

import * as Popover from "@radix-ui/react-popover";

import { hints } from "@/lib/hints";
import type { HintKey } from "@/lib/hints";

/** A small "?" button that opens a plain-language explanation. */
export function Hint({ term, label }: { term: HintKey; label?: string }) {
  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <button
          type="button"
          className="hint-button"
          aria-label={`Explain ${label ?? term}`}
        >
          ?
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          className="hint-content"
          sideOffset={6}
          collisionPadding={12}
        >
          {hints[term]}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
