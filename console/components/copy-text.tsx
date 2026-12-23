"use client";

import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { BTN_GHOST } from "@/lib/ui";

export function CopyText({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      /* clipboard blocked: the text can still be selected on the page */
    }
  };
  return (
    <button type="button" onClick={copy} className={`touch-h ${BTN_GHOST}`}>
      {copied ? <Check className="h-3.5 w-3.5" aria-hidden /> : <Copy className="h-3.5 w-3.5" aria-hidden />}
      <span aria-live="polite">{copied ? "Copied" : label}</span>
    </button>
  );
}
