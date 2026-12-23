"use client";

import { createContext, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { SITE_COOKIE, shownSite } from "@/lib/site-memory";

const ShownSite = createContext("");

/** The site the console is showing now: from the address, else the one picked earlier. "" = all sites. */
export const useShownSite = () => useContext(ShownSite);

function remember(slug: string) {
  const secure = window.location.protocol === "https:" ? "; secure" : "";
  document.cookie = slug
    ? `${SITE_COOKIE}=${encodeURIComponent(slug)}; path=/; max-age=31536000; samesite=lax${secure}`
    : `${SITE_COOKIE}=; path=/; max-age=0; samesite=lax${secure}`;
}

/** Written from the page that is really open, not in the middleware: Next.js prefetches links to other sites. */
export function SiteMemoryProvider({
  initial,
  slugs,
  children,
}: {
  initial: string;
  slugs: string[];
  children: ReactNode;
}) {
  const [remembered, setRemembered] = useState(initial);
  const shown = shownSite(usePathname(), new URLSearchParams(useSearchParams()), remembered);
  const known = slugs.includes(shown);
  const listLoaded = slugs.length > 0;

  useEffect(() => {
    if (!listLoaded) return; // the engine did not answer: keep what is saved
    const next = known ? shown : ""; // a site that was deleted, or a mistyped address
    setRemembered(next);
    remember(next);
  }, [shown, known, listLoaded]);

  return <ShownSite.Provider value={known || !listLoaded ? shown : ""}>{children}</ShownSite.Provider>;
}
