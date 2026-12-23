"use client";

// Client-side interaction primitives:
// pending states on every server-action button, custom themed modal confirm before destructive actions.

import { useEffect, useRef, useState } from "react";
import { createPortal, useFormStatus } from "react-dom";
import { AlertTriangle, CircleHelp, Loader2, X } from "lucide-react";
import type { MouseEventHandler, ReactNode } from "react";

export function PendingButton({
  children,
  className = "",
  confirmMessage,
  confirmTitle = "Please confirm",
  confirmButtonLabel = "Confirm",
  cancelButtonLabel = "Cancel",
  confirmVariant = "primary",
  pendingLabel,
  disabled,
  leftIcon,
  title,
  name,
  value,
  "aria-label": ariaLabel,
}: {
  children: ReactNode;
  className?: string;
  confirmMessage?: string;
  confirmTitle?: string;
  confirmButtonLabel?: string;
  cancelButtonLabel?: string;
  /** "danger" is for what cannot be undone, such as a delete. */
  confirmVariant?: "danger" | "primary";
  pendingLabel?: string;
  disabled?: boolean;
  leftIcon?: ReactNode;
  title?: string;
  name?: string;
  value?: string;
  "aria-label"?: string;
}) {
  const { pending } = useFormStatus();
  const [submitting, setSubmitting] = useState(false);
  const inFlight = useRef(false);
  const sawPending = useRef(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const btnRef = useRef<HTMLButtonElement>(null);
  const confirmBtnRef = useRef<HTMLButtonElement>(null);
  const previouslyFocused = useRef<HTMLElement | null>(null);
  const busy = pending || submitting;

  // Release the local double-submit guard when the server action settles.
  useEffect(() => {
    if (pending) {
      sawPending.current = true;
    } else if (sawPending.current) {
      sawPending.current = false;
      inFlight.current = false;
      setSubmitting(false);
    }
  }, [pending]);

  // If the submit never became pending (native validation blocked it), release shortly after.
  useEffect(() => {
    if (!submitting || pending) return;
    const timer = window.setTimeout(() => {
      if (!sawPending.current) {
        inFlight.current = false;
        setSubmitting(false);
      }
    }, 1200);
    return () => window.clearTimeout(timer);
  }, [submitting, pending]);

  useEffect(() => {
    if (!showConfirm) return;
    previouslyFocused.current = document.activeElement as HTMLElement | null;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setShowConfirm(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    // focus the confirm button
    setTimeout(() => confirmBtnRef.current?.focus(), 0);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      previouslyFocused.current?.focus?.();
    };
  }, [showConfirm]);

  const handleClick: MouseEventHandler<HTMLButtonElement> = (e) => {
    if (busy || disabled || inFlight.current) {
      e.preventDefault();
      return;
    }
    if (confirmMessage) {
      e.preventDefault();
      setShowConfirm(true);
      return;
    }
    // Synchronous guard: React's pending state arrives a render later, so a
    // rapid second click would otherwise submit the form twice.
    inFlight.current = true;
    setSubmitting(true);
  };

  const handleConfirm = () => {
    if (inFlight.current) return;
    setShowConfirm(false);
    const form = btnRef.current?.form;
    if (!form) return;
    inFlight.current = true;
    setSubmitting(true);
    // Dispatch submit request programmatically
    form.requestSubmit(btnRef.current);
  };

  return (
    <>
      <button
        ref={btnRef}
        type="submit"
        name={name}
        value={value}
        // Never disable on `submitting`: it is set inside the click handler, React re-renders before the
        // browser's default action runs, and a disabled button submits nothing. `inFlight` blocks double clicks.
        disabled={pending || disabled}
        aria-busy={busy || undefined}
        aria-label={ariaLabel}
        title={title}
        onClick={handleClick}
        className={className}
      >
        {busy ? (
          <>
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden />
            <span aria-hidden={pendingLabel ? true : undefined}>{pendingLabel ?? children}</span>
            <span className="sr-only">{pendingLabel ?? "Working…"}</span>
          </>
        ) : (
          <>
            {leftIcon}
            {children}
          </>
        )}
      </button>

      {/* On the page body: inside a table row it took over the row's fading, alignment and layer. */}
      {showConfirm && createPortal(
        <div className="fixed inset-0 z-[100] flex items-center justify-center p-4">
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-sm transition-opacity animate-in fade-in duration-150"
            onClick={() => setShowConfirm(false)}
            aria-hidden
          />
          <div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="confirm-modal-title"
            aria-describedby="confirm-modal-desc"
            className="relative w-full max-w-md rounded-2xl border border-line bg-surface-lowest p-6 shadow-2xl animate-in zoom-in-95 duration-150 z-10"
          >
            {/* Header Icon & Close */}
            <div className="flex items-start justify-between gap-4">
              <div
                className={`flex h-10 w-10 items-center justify-center rounded-xl border ${
                  confirmVariant === "danger"
                    ? "border-rose-500/30 bg-rose-500/10 text-rose-400"
                    : "border-primary-container/30 bg-primary-container/10 text-primary-container"
                }`}
              >
                {confirmVariant === "danger" ? <AlertTriangle className="h-5 w-5" aria-hidden /> : <CircleHelp className="h-5 w-5" aria-hidden />}
              </div>
              <button
                type="button"
                onClick={() => setShowConfirm(false)}
                className="rounded-lg p-1 text-secondary hover:bg-surface-container hover:text-ink transition-colors"
                aria-label="Close dialog"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Title & Description */}
            <div className="mt-4 space-y-2">
              <h3 id="confirm-modal-title" className="text-base font-semibold text-ink tracking-tight font-headline">
                {confirmTitle}
              </h3>
              <p id="confirm-modal-desc" className="text-xs text-secondary leading-relaxed">
                {confirmMessage}
              </p>
            </div>

            {/* Actions */}
            <div className="mt-6 flex items-center justify-end gap-2.5">
              <button
                type="button"
                onClick={() => setShowConfirm(false)}
                className="px-3.5 py-1.5 rounded-lg border border-line bg-surface-container hover:bg-surface-high text-xs font-medium text-secondary hover:text-ink transition-colors cursor-pointer"
              >
                {cancelButtonLabel}
              </button>
              <button
                ref={confirmBtnRef}
                type="button"
                onClick={handleConfirm}
                className={`px-4 py-1.5 rounded-lg text-xs font-semibold text-white transition-all cursor-pointer shadow-xs ${
                  confirmVariant === "danger"
                    ? "bg-rose-600 hover:bg-rose-500 active:scale-[0.98]"
                    : "bg-primary-container hover:brightness-110 active:scale-[0.98]"
                }`}
              >
                {confirmButtonLabel}
              </button>
            </div>
          </div>
        </div>,
        document.body,
      )}
    </>
  );
}
