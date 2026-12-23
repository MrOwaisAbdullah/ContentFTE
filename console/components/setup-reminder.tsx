"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ArrowRight } from "lucide-react";
import { useShownSite } from "./site-memory";
import { reminderFor, type UnfinishedSite } from "@/lib/setup-reminder";
import { BTN_PRIMARY } from "@/lib/ui";

export function SetupReminder({ unfinished }: { unfinished: UnfinishedSite[] }) {
  const site = reminderFor(usePathname(), useShownSite(), unfinished);
  if (!site) return null;
  return (
    <section
      aria-label="Unfinished setup"
      className="mb-6 flex flex-col gap-3 rounded-xl border border-accent/50 bg-accent/10 px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
    >
      <p className="min-w-0 text-sm text-ink">
        <span className="font-semibold">Finish setting up {site.name}.</span>{" "}
        <span className="text-ink-dim">
          {site.done} of {site.total} steps done. Next: {site.next}.
        </span>
      </p>
      <Link href={site.href} className={`touch-h ${BTN_PRIMARY} shrink-0 justify-center`}>
        Continue setup <ArrowRight className="h-3.5 w-3.5" aria-hidden />
      </Link>
    </section>
  );
}
