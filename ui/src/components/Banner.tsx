"use client";

import type { ErrorDetail } from "@/lib/schemas";

/** Inline error banner with a retry action; never covers the last good result. */
export function Banner({
  error,
  onRetry,
}: {
  error: ErrorDetail | null;
  onRetry: () => void;
}) {
  if (error === null) {
    return null;
  }
  return (
    <div className="banner" role="alert">
      <span>{error.message}</span>
      <button type="button" className="banner-retry" onClick={onRetry}>
        Retry
      </button>
    </div>
  );
}
