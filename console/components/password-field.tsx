"use client";

import { useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { passwordStrength } from "@/lib/password-strength";

/**
 * Password input with a show/hide eye (plan A2). The button keeps focus in the input
 * (`onMouseDown` prevents focus loss) and exposes `aria-pressed` for screen readers.
 * Callers keep a real `<label htmlFor>`; `ariaLabel` is a defensive fallback for the input.
 */
export function PasswordField({
  id,
  name,
  ariaLabel,
  autoComplete,
  autoFocus = false,
  required = false,
  minLength,
  className = "",
  onCapsLockChange,
  onValueChange,
}: {
  id: string;
  name: string;
  ariaLabel?: string;
  autoComplete?: string;
  autoFocus?: boolean;
  required?: boolean;
  minLength?: number;
  className?: string;
  onCapsLockChange?: (on: boolean) => void;
  onValueChange?: (value: string) => void;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="relative">
      <input
        id={id}
        name={name}
        type={visible ? "text" : "password"}
        aria-label={ariaLabel || undefined}
        autoComplete={autoComplete}
        autoFocus={autoFocus}
        required={required}
        minLength={minLength}
        onChange={(event) => onValueChange?.(event.target.value)}
        onKeyUp={(event) => onCapsLockChange?.(event.getModifierState("CapsLock"))}
        onKeyDown={(event) => onCapsLockChange?.(event.getModifierState("CapsLock"))}
        className={`w-full rounded-md border border-line bg-page px-3 py-2.5 pr-11 text-sm outline-none focus:border-accent ${className}`}
      />
      <button
        type="button"
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => setVisible((v) => !v)}
        aria-pressed={visible}
        aria-label={visible ? "Hide password" : "Show password"}
        title={visible ? "Hide password" : "Show password"}
        className="touch-target absolute right-1.5 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-md text-ink-faint transition-colors hover:bg-surface-container hover:text-ink focus-visible:outline-2 focus-visible:outline-accent"
      >
        {visible ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
      </button>
    </div>
  );
}

/** Local strength bar for set/change password forms (plan A3). */
export function PasswordStrengthMeter({ password }: { password: string }) {
  const { score, label, hints } = passwordStrength(password);
  const colors = ["bg-rose-400", "bg-rose-400", "bg-gold", "bg-tertiary", "bg-tertiary"];
  if (!password) return null;
  return (
    <div className="mt-2 space-y-1.5" aria-live="polite">
      <div className="flex items-center justify-between text-[11px]">
        <span className="text-ink-faint">Password strength</span>
        <span className={score >= 3 ? "text-tertiary" : score >= 2 ? "text-gold" : "text-rose-300"}>{label}</span>
      </div>
      <div className="grid grid-cols-4 gap-1" aria-hidden>
        {[1, 2, 3, 4].map((n) => (
          <span
            key={n}
            className={`h-1.5 rounded-full ${n <= score ? colors[score] : "bg-surface-container-high"}`}
          />
        ))}
      </div>
      {hints.length ? <p className="text-[11px] text-ink-faint">{hints.join(" · ")}</p> : null}
    </div>
  );
}
