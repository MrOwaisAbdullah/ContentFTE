"use client";

import { useTransition } from "react";
import { useRouter } from "next/navigation";
import { CustomSiteSelect } from "./custom-site-select";
import { startNavProgress } from "./nav-progress";

export function SiteFilterSelect({
  sites,
  current,
  basePath = "/articles/keywords",
}: {
  sites: { slug: string; name?: string }[];
  current: string;
  basePath?: string;
}) {
  const router = useRouter();
  const [, startTransition] = useTransition();

  return (
    <CustomSiteSelect
      sites={sites.map((s) => ({ slug: s.slug, name: s.name || s.slug }))}
      currentSite={current}
      onSelect={(newSlug) => {
        const href = newSlug ? `${basePath}?site=${encodeURIComponent(newSlug)}` : basePath;
        startTransition(() => {
          startNavProgress("site-filter");
          router.push(href, { scroll: false });
        });
      }}
    />
  );
}
