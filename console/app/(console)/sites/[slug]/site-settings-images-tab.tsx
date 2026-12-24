"use client";

// Images tab of the site settings screen (CON-12): the featured picture, then the pictures inside the post.
import { IMAGE_PREF_OPTIONS, VLM_OPTIONS } from "./site-settings-shared";
import Link from "next/link";
import type { SiteSetup } from "@/lib/engine";
import { pictureConnection } from "@/lib/image-result";
import { Alert } from "@/lib/ui";
import { setupStepHref } from "./setup-steps";
import { ImageLook } from "./site-settings-image-look";

export interface ImagesTabProps {
  slug: string;
  imagePreference: string;
  setImagePreference: (v: string) => void;
  stockThreshold: number;
  setStockThreshold: (v: number) => void;
  maxRevisions: number;
  setMaxRevisions: (v: number) => void;
  vlmModel: string;
  setVlmModel: (v: string) => void;
  /** Which picture services are connected; undefined when unknown or already shown above the form. */
  pictures?: SiteSetup["pictures"];
  /** The site's saved image group, for the look controls. */
  look: Record<string, unknown>;
}

export function ImagesTab({
  slug,
  imagePreference,
  setImagePreference,
  stockThreshold,
  setStockThreshold,
  maxRevisions,
  setMaxRevisions,
  vlmModel,
  setVlmModel,
  pictures,
  look,
}: ImagesTabProps) {
  return (
    <div className="space-y-10 animate-fadeIn">
      {pictures && !pictures.ai ? (
        <Alert tone="warn">
          {pictures.stock ? "Only stock photos work now." : `Posts get no pictures, because ${pictureConnection(pictures).why}.`}{" "}
          <Link href={setupStepHref(slug, "images")} className="font-semibold underline">{pictureConnection(pictures).button || "Connect AI pictures"}</Link>
        </Alert>
      ) : null}
      <section aria-labelledby="featured-picture" className="space-y-4">
        <div>
          <h3 id="featured-picture" className="text-base font-semibold text-ink">Featured picture</h3>
          <p className="mt-0.5 text-sm text-ink-faint">The main picture of each post, also shown when the link is shared.</p>
        </div>
        <ImageLook
          slug={slug}
          look={look}
          imagePreference={imagePreference}
          onAllowAi={() => setImagePreference("stock_first")}
        />
      </section>

      <section aria-labelledby="inpost-pictures" className="space-y-4 border-t border-line/60 pt-8">
        <div>
          <h3 id="inpost-pictures" className="text-base font-semibold text-ink">Pictures inside the post</h3>
          <p className="mt-0.5 text-sm text-ink-faint">The smaller pictures between the sections.</p>
        </div>
        <div role="radiogroup" aria-labelledby="inpost-pictures" className="grid grid-cols-1 gap-3 md:grid-cols-3">
          {IMAGE_PREF_OPTIONS.map((opt) => {
            const isSelected = imagePreference === opt.value;
            return (
              <label
                key={opt.value}
                className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition-colors focus-within:ring-2 focus-within:ring-accent ${
                  isSelected ? "border-accent bg-accent/10" : "border-line bg-card hover:border-ink-faint"
                }`}
              >
                <input
                  type="radio"
                  name="image_preference"
                  value={opt.value}
                  checked={isSelected}
                  onChange={() => setImagePreference(opt.value)}
                  className="mt-0.5 h-4 w-4 shrink-0 accent-accent"
                />
                <span>
                  <span className="block text-sm font-semibold text-ink">{opt.label}</span>
                  <span className="block text-xs text-ink-faint">{opt.sub}</span>
                </span>
              </label>
            );
          })}
        </div>
      </section>

      {/* Closed by default, still part of the form. */}
      <details className="rounded-xl border border-line p-4">
        <summary className="touch-h flex cursor-pointer items-center text-sm font-semibold text-ink">
          Quality checks (most sites can leave these)
        </summary>
        <div className="mt-4 grid grid-cols-1 gap-6 sm:grid-cols-2">
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label htmlFor="site-cadence-settings-stock-relevancy-threshold" className="block text-xs font-semibold text-ink">
                How closely stock photos must match
              </label>
              <span className="font-mono text-xs font-bold text-accent">{stockThreshold}%</span>
            </div>
            <input
              id="site-cadence-settings-stock-relevancy-threshold"
              type="range"
              name="stock_relevancy_threshold"
              min="10"
              max="90"
              step="5"
              value={stockThreshold}
              onChange={(e) => setStockThreshold(parseInt(e.target.value, 10))}
              className="w-full accent-accent"
            />
            <p className="text-xs text-ink-faint">Low accepts more photos. High keeps only close matches.</p>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="site-cadence-settings-max-revisions" className="block text-xs font-semibold text-ink">
              Tries per picture
            </label>
            <input
              id="site-cadence-settings-max-revisions"
              type="number"
              name="max_revisions"
              min="1"
              max="3"
              value={maxRevisions}
              onChange={(e) => setMaxRevisions(parseInt(e.target.value, 10) || 1)}
              className="w-20 rounded-lg border border-line bg-card px-3 py-2 font-mono text-sm text-ink focus:border-accent focus:outline-none"
            />
            <p className="text-xs text-ink-faint">How many times to try when the check rejects a picture.</p>
          </div>

          <div className="space-y-1.5 sm:col-span-2">
            <label htmlFor="site-cadence-settings-vlm-model" className="block text-xs font-semibold text-ink">
              AI that checks each picture
            </label>
            <select
              id="site-cadence-settings-vlm-model"
              name="vlm_model"
              value={vlmModel}
              onChange={(e) => setVlmModel(e.target.value)}
              className="w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
            >
              {VLM_OPTIONS.map((v) => (
                <option key={v.value} value={v.value}>
                  {v.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </details>
    </div>
  );
}
