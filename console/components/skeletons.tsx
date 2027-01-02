// Shared skeleton primitives shaped like each console section (plan F.23).
// Used by per-section `loading.tsx` files and by Suspense fallbacks so a
// filter change shows a skeleton for just the data area.

import type { ReactNode } from "react";

export function SkeletonBar({ className = "" }: { className?: string }) {
  return <div className={`skeleton animate-pulse rounded-md ${className}`} />;
}

export function SkeletonPageHeader({
  titleWidth = "w-56",
  meta = true,
}: {
  titleWidth?: string;
  meta?: boolean;
}) {
  return (
    <div className="flex flex-col gap-4 border-b border-line/70 pb-5 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0 space-y-2.5">
        {meta ? <SkeletonBar className="h-3 w-32" /> : null}
        <SkeletonBar className={`h-7 ${titleWidth}`} />
        <SkeletonBar className="h-3.5 w-80 max-w-full" />
      </div>
      <SkeletonBar className="h-8 w-24 shrink-0" />
    </div>
  );
}

export function SkeletonKpis({
  count = 4,
  cols = "sm:grid-cols-2 lg:grid-cols-4",
}: {
  count?: number;
  cols?: string;
}) {
  return (
    <div className={`grid grid-cols-1 gap-4 ${cols}`}>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="space-y-3 rounded-xl border border-line bg-card p-5">
          <div className="flex items-center justify-between">
            <SkeletonBar className="h-3 w-24" />
            <SkeletonBar className="h-5 w-5 rounded-lg" />
          </div>
          <SkeletonBar className="h-7 w-20" />
          <SkeletonBar className="h-3 w-32" />
        </div>
      ))}
    </div>
  );
}

export function SkeletonPills({ count = 6 }: { count?: number }) {
  return (
    <div className="flex flex-wrap gap-2">
      {Array.from({ length: count }, (_, i) => (
        <SkeletonBar key={i} className={`h-7 rounded-full ${i === 0 ? "w-20" : "w-24"}`} />
      ))}
    </div>
  );
}

export function SkeletonTable({
  columns = 6,
  rows = 8,
  minWidth = "",
  rowHeight = "h-10",
}: {
  columns?: number;
  rows?: number;
  minWidth?: string;
  rowHeight?: string;
}) {
  return (
    <div className="overflow-hidden rounded-xl border border-line bg-card">
      <div className={`overflow-x-auto ${minWidth}`}>
        <div className="min-w-full">
          <div className="flex items-center gap-4 border-b border-line bg-surface/40 px-4 py-3">
            {Array.from({ length: columns }, (_, i) => (
              <SkeletonBar key={i} className={`h-3 flex-1 ${i === 1 ? "max-w-28" : ""}`} />
            ))}
          </div>
          <div className="divide-y divide-line/50">
            {Array.from({ length: rows }, (_, r) => (
              <div key={r} className={`flex items-center gap-4 px-4 py-3 ${rowHeight}`}>
                {Array.from({ length: columns }, (_, c) => (
                  <SkeletonBar
                    key={c}
                    className={`h-3 flex-1 ${c === 0 ? "max-w-64" : c === columns - 1 ? "max-w-16" : "max-w-28"}`}
                  />
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export function SkeletonCards({ count = 4, className = "" }: { count?: number; className?: string }) {
  return (
    <div className={`space-y-3 ${className}`}>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="space-y-2 rounded-xl border border-line bg-card px-4 py-3">
          <div className="flex items-center gap-2">
            <SkeletonBar className="h-4 w-48" />
            <SkeletonBar className="h-5 w-16 rounded-full" />
          </div>
          <SkeletonBar className={`h-3 ${i % 2 ? "w-2/3" : "w-1/2"}`} />
        </div>
      ))}
    </div>
  );
}

function SkeletonFrame({ children, className = "space-y-6" }: { children: ReactNode; className?: string }) {
  return (
    <div className={className} role="status" aria-live="polite" aria-busy="true">
      <span className="sr-only">Loading…</span>
      {children}
    </div>
  );
}

/* ── Section-shaped skeletons ─────────────────────────────────────────── */

export function PipelineSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-64" meta={false} />
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <SkeletonPills count={6} />
        <SkeletonBar className="h-8 w-full sm:w-56" />
      </div>
      <SkeletonTable columns={7} rows={8} />
    </SkeletonFrame>
  );
}

export function KeywordsSkeleton() {
  return (
    <SkeletonFrame className="space-y-8">
      <SkeletonPageHeader titleWidth="w-80" />
      <SkeletonKpis count={4} />
      <div className="space-y-3 rounded-xl border border-line bg-card p-6">
        <SkeletonBar className="h-4 w-56" />
        <div className="grid gap-3 md:grid-cols-12">
          <SkeletonBar className="h-9 md:col-span-5" />
          <SkeletonBar className="h-9 md:col-span-3" />
          <SkeletonBar className="h-9 md:col-span-2" />
          <SkeletonBar className="h-9 md:col-span-2" />
        </div>
      </div>
      <div className="space-y-0 overflow-hidden rounded-xl border border-line bg-card">
        <div className="space-y-3 border-b border-line p-4 sm:p-6">
          <SkeletonPills count={5} />
        </div>
        <div className="space-y-2 p-4">
          {Array.from({ length: 8 }, (_, i) => (
            <SkeletonBar key={i} className="h-9 w-full" />
          ))}
        </div>
      </div>
    </SkeletonFrame>
  );
}

export function ResearchSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-72" meta={false} />
      <SkeletonTable columns={8} rows={8} />
    </SkeletonFrame>
  );
}

export function BriefsSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-64" meta={false} />
      <SkeletonCards count={6} />
    </SkeletonFrame>
  );
}

export function LogsSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-28" />
      <SkeletonPills count={6} />
      <div className="space-y-3">
        <SkeletonBar className="h-4 w-56" />
        <div className="space-y-2">
          {Array.from({ length: 8 }, (_, i) => (
            <SkeletonBar key={i} className="h-9 w-full rounded-lg" />
          ))}
        </div>
      </div>
      <div className="space-y-3">
        <SkeletonBar className="h-4 w-44" />
        <SkeletonTable columns={5} rows={5} />
      </div>
    </SkeletonFrame>
  );
}

export function InsightsSkeleton() {
  return (
    <SkeletonFrame className="space-y-8">
      <div className="space-y-4 border-b border-line pb-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <SkeletonBar className="h-3 w-56" />
          <SkeletonBar className="h-8 w-64" />
        </div>
        <SkeletonBar className="h-8 w-80 max-w-full" />
        <SkeletonBar className="h-3.5 w-full max-w-xl" />
      </div>
      <SkeletonKpis count={4} />
      <div className="grid items-start gap-6 lg:grid-cols-12">
        <div className="h-64 rounded-xl border border-line bg-card lg:col-span-8" />
        <div className="h-64 rounded-xl border border-line bg-card lg:col-span-4" />
      </div>
      <SkeletonTable columns={6} rows={6} />
    </SkeletonFrame>
  );
}

export function SitesSkeleton() {
  return (
    <SkeletonFrame className="space-y-8">
      <SkeletonPageHeader titleWidth="w-32" />
      <SkeletonKpis count={4} />
      <div className="grid items-start gap-8 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-7 xl:col-span-8">
          <div className="space-y-4 rounded-xl border border-line bg-card p-6">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
              <div className="space-y-2">
                <SkeletonBar className="h-4 w-48" />
                <SkeletonBar className="h-3 w-56" />
              </div>
              <SkeletonPills count={5} />
            </div>
            <SkeletonBar className="h-64 w-full rounded-lg" />
          </div>
        </div>
        <div className="space-y-4 lg:col-span-5 xl:col-span-4">
          <div className="space-y-4 rounded-xl border border-line bg-card p-6">
            <SkeletonBar className="h-4 w-28" />
            {Array.from({ length: 4 }, (_, i) => (
              <div key={i} className="space-y-1.5">
                <SkeletonBar className="h-3 w-24" />
                <SkeletonBar className="h-9 w-full" />
              </div>
            ))}
            <SkeletonBar className="h-10 w-full rounded-lg" />
          </div>
        </div>
      </div>
    </SkeletonFrame>
  );
}

export function ArticleDetailSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-96 max-w-full" />
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-3 rounded-xl border border-line bg-card p-6 lg:col-span-8">
          <SkeletonBar className="h-5 w-2/3" />
          {Array.from({ length: 10 }, (_, i) => (
            <SkeletonBar key={i} className={`h-3 ${i % 3 === 2 ? "w-2/3" : "w-full"}`} />
          ))}
        </div>
        <div className="space-y-3 lg:col-span-4">
          <div className="h-40 rounded-xl border border-line bg-card" />
          <div className="h-40 rounded-xl border border-line bg-card" />
        </div>
      </div>
    </SkeletonFrame>
  );
}

/* One per page, so what is loading is recognisable. */

function SkeletonPanel({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`space-y-4 rounded-xl border border-line bg-card p-5 ${className}`}>{children}</div>;
}

function SkeletonFields({ count, columns = "" }: { count: number; columns?: string }) {
  return (
    <div className={`grid gap-4 ${columns}`}>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="space-y-1.5">
          <SkeletonBar className="h-3 w-24" />
          <SkeletonBar className="h-9 w-full" />
        </div>
      ))}
    </div>
  );
}

function SkeletonRows({ count }: { count: number }) {
  return (
    <div className="space-y-3">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="flex items-center justify-between gap-4">
          <SkeletonBar className={`h-3.5 ${i % 2 ? "w-1/2" : "w-2/3"}`} />
          <SkeletonBar className="h-6 w-16 shrink-0 rounded-full" />
        </div>
      ))}
    </div>
  );
}

export function HomeSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-40" meta={false} />
      <SkeletonPanel>
        <SkeletonBar className="h-5 w-64" />
        <SkeletonBar className="h-3.5 w-full max-w-lg" />
        <SkeletonBar className="h-8 w-32" />
      </SkeletonPanel>
      <SkeletonKpis count={4} />
      <div className="grid gap-6 lg:grid-cols-2">
        <SkeletonPanel><SkeletonBar className="h-4 w-40" /><SkeletonRows count={5} /></SkeletonPanel>
        <SkeletonPanel><SkeletonBar className="h-4 w-40" /><SkeletonRows count={5} /></SkeletonPanel>
      </div>
    </SkeletonFrame>
  );
}

export function ReviewSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-44" meta={false} />
      {Array.from({ length: 3 }, (_, i) => (
        <SkeletonPanel key={i}>
          <div className="flex items-center justify-between gap-4">
            <SkeletonBar className="h-5 w-1/2" />
            <SkeletonBar className="h-6 w-20 rounded-full" />
          </div>
          <SkeletonBar className="h-3 w-full" />
          <SkeletonBar className="h-3 w-3/4" />
          <div className="flex gap-2"><SkeletonBar className="h-8 w-24" /><SkeletonBar className="h-8 w-24" /></div>
        </SkeletonPanel>
      ))}
    </SkeletonFrame>
  );
}

export function PublishSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-36" meta={false} />
      <SkeletonTable columns={5} rows={6} rowHeight="h-14" />
    </SkeletonFrame>
  );
}

export function AfterPublishingSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-56" meta={false} />
      {["w-40", "w-32", "w-44"].map((w) => (
        <SkeletonPanel key={w}><SkeletonBar className={`h-4 ${w}`} /><SkeletonRows count={3} /></SkeletonPanel>
      ))}
    </SkeletonFrame>
  );
}

export function SiteOverviewSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-64" />
      <div className="grid gap-6 lg:grid-cols-12">
        <SkeletonPanel className="lg:col-span-7"><SkeletonBar className="h-4 w-40" /><SkeletonRows count={6} /></SkeletonPanel>
        <SkeletonPanel className="lg:col-span-5"><SkeletonBar className="h-4 w-32" /><SkeletonRows count={4} /></SkeletonPanel>
      </div>
    </SkeletonFrame>
  );
}

export function SiteSettingsSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-56" />
      <SkeletonPanel>
        <div className="border-b border-line/60 pb-4"><SkeletonPills count={7} /></div>
        <SkeletonFields count={4} />
        <SkeletonBar className="h-9 w-32" />
      </SkeletonPanel>
    </SkeletonFrame>
  );
}

export function SiteSetupSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-48" meta={false} />
      <div className="grid gap-6 lg:grid-cols-12">
        <SkeletonPanel className="lg:col-span-4"><SkeletonRows count={6} /></SkeletonPanel>
        <SkeletonPanel className="lg:col-span-8"><SkeletonBar className="h-5 w-56" /><SkeletonFields count={3} /></SkeletonPanel>
      </div>
    </SkeletonFrame>
  );
}

export function FormSkeleton() {
  return (
    <SkeletonFrame className="mx-auto max-w-3xl space-y-6">
      <SkeletonPageHeader titleWidth="w-48" meta={false} />
      <SkeletonPanel><SkeletonFields count={4} /><SkeletonBar className="h-10 w-36" /></SkeletonPanel>
    </SkeletonFrame>
  );
}

export function KeysSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-44" meta={false} />
      <SkeletonPanel><SkeletonBar className="h-4 w-32" /><SkeletonFields count={8} columns="md:grid-cols-2" /></SkeletonPanel>
      <SkeletonPanel><SkeletonBar className="h-4 w-40" /><SkeletonRows count={3} /></SkeletonPanel>
    </SkeletonFrame>
  );
}

export function GuidesSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-28" meta={false} />
      <SkeletonCards count={5} />
    </SkeletonFrame>
  );
}

export function UsersSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-28" meta={false} />
      <SkeletonTable columns={4} rows={5} />
    </SkeletonFrame>
  );
}

export function AccountSkeleton() {
  return (
    <SkeletonFrame>
      <SkeletonPageHeader titleWidth="w-36" meta={false} />
      <div className="grid gap-6 lg:grid-cols-2">
        <SkeletonPanel><SkeletonBar className="h-4 w-40" /><SkeletonFields count={3} /></SkeletonPanel>
        <SkeletonPanel><SkeletonBar className="h-4 w-32" /><SkeletonFields count={2} /></SkeletonPanel>
      </div>
    </SkeletonFrame>
  );
}
