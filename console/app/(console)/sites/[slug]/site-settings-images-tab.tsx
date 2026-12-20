"use client";

// AI images and VLM tab of the site settings screen (CON-12).
import { IMAGE_PREF_OPTIONS, VLM_OPTIONS } from "./site-settings-shared";
import { ImageLook } from "./site-settings-image-look";

export interface ImagesTabProps {
  imagePreference: string;
  setImagePreference: (v: string) => void;
  stockThreshold: number;
  setStockThreshold: (v: number) => void;
  maxRevisions: number;
  setMaxRevisions: (v: number) => void;
  vlmModel: string;
  setVlmModel: (v: string) => void;
  /** The site's saved image group, for the look controls. */
  look: Record<string, unknown>;
}

export function ImagesTab({
  imagePreference,
  setImagePreference,
  stockThreshold,
  setStockThreshold,
  maxRevisions,
  setMaxRevisions,
  vlmModel,
  setVlmModel,
  look,
}: ImagesTabProps) {
  return (
    <div className="space-y-6 animate-fadeIn">
      <div className="space-y-2">
        <span className="block text-xs font-semibold uppercase tracking-wider text-ink" id="image-pref-label">
          Visual Media Pipeline Strategy
        </span>
        <div role="radiogroup" aria-labelledby="image-pref-label" className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {IMAGE_PREF_OPTIONS.map((opt) => {
            const isSelected = imagePreference === opt.value;
            return (
              <label
                key={opt.value}
                className={`flex flex-col p-3 rounded-xl border cursor-pointer transition-all ${
                  isSelected
                    ? "border-accent bg-accent/10 shadow-xs ring-1 ring-accent"
                    : "border-line bg-card hover:border-line-dim hover:bg-surface/30"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className={`text-xs font-bold ${isSelected ? "text-accent" : "text-ink"}`}>{opt.label}</span>
                  <input
                    type="radio"
                    name="image_preference"
                    value={opt.value}
                    checked={isSelected}
                    onChange={() => setImagePreference(opt.value)}
                    className="h-3.5 w-3.5 accent-accent"
                  />
                </div>
                <span className="mt-1 text-[11px] text-ink-faint leading-snug">{opt.sub}</span>
              </label>
            );
          })}
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
        <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20">
          <div className="flex items-center justify-between">
            <label htmlFor="site-cadence-settings-stock-relevancy-threshold" className="block text-xs font-semibold text-ink">
              Stock Photo Match Threshold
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
          <p className="text-[11px] text-ink-faint">
            Lower values (30%) accept broader matching real photos from Pexels. Higher values (80%+) enforce
            strict keyword overlap.
          </p>
        </div>

        <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20">
          <label htmlFor="site-cadence-settings-max-revisions" className="block text-xs font-semibold text-ink">
            Max Image Revision Attempts
          </label>
          <div className="flex items-center gap-2 mt-1">
            <input
              id="site-cadence-settings-max-revisions"
              type="number"
              name="max_revisions"
              min="1"
              max="3"
              value={maxRevisions}
              onChange={(e) => setMaxRevisions(parseInt(e.target.value, 10) || 1)}
              className="w-20 px-3 py-1.5 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
            />
            <span className="text-xs text-ink-faint">attempts per slot</span>
          </div>
          <p className="text-[11px] text-ink-faint mt-1">
            Number of times the image generator can retry if VLM judges quality as poor.
          </p>
        </div>
      </div>

      <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20">
        <label htmlFor="site-cadence-settings-vlm-model" className="block text-xs font-semibold text-ink">
          VLM Image Quality Judge Model
        </label>
        <select
          id="site-cadence-settings-vlm-model"
          name="vlm_model"
          value={vlmModel}
          onChange={(e) => setVlmModel(e.target.value)}
          className="w-full px-3 py-2 rounded-lg border border-line bg-card text-xs text-ink focus:outline-none focus:border-accent"
        >
          {VLM_OPTIONS.map((v) => (
            <option key={v.value} value={v.value}>
              {v.label}
            </option>
          ))}
        </select>
        <p className="text-[11px] text-ink-faint mt-1">
          The vision language model that scores generated images on relevance, style artifacts, and text rendering
          before publishing.
        </p>
      </div>

      <ImageLook look={look} />
    </div>
  );
}
