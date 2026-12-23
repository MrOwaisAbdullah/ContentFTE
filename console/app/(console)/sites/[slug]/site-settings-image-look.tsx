"use client";

// Featured picture: size, background, colours, style and the headline the engine draws on it (lib/image_look.py),
// beside a preview that is a sketch at once and a real picture on request.
import { useState, useTransition } from "react";
import { AlertTriangle, ImageIcon, Loader2 } from "lucide-react";
import { previewImageAction } from "@/actions/instances";
import type { ImagePreview } from "@/lib/engine";
import {
  AVOID_MAX,
  BACKGROUND_OPTIONS,
  NOTES_MAX,
  POSITION_OPTIONS,
  SIZE_OPTIONS,
  STYLE_OPTIONS,
  TEXT_COLOR_OPTIONS,
  TEXT_SOURCE_OPTIONS,
  normalizeHex,
} from "@/lib/image-look";
import { ImageSketch, SKETCH_RATIO } from "./image-sketch";

const field =
  "w-full px-3 py-2 rounded-lg border border-line bg-card text-sm text-ink focus:outline-none focus:border-accent";
const labelText = "block text-xs font-semibold text-ink";
const card = (on: boolean) =>
  `cursor-pointer rounded-lg border transition-colors focus-within:ring-2 focus-within:ring-accent ${
    on ? "border-accent bg-accent/10" : "border-line bg-card hover:border-ink-faint"
  }`;

type Look = Record<string, unknown>;
const s = (v: unknown, d = "") => (typeof v === "string" && v ? v : d);

/** A colour picker and its hex code, always showing the same colour. Empty = the built-in colour. */
function Color({ name, label, value, onChange, fallback }: {
  name: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  fallback: string;
}) {
  const ok = normalizeHex(value);
  const wrong = value !== "" && !ok;
  return (
    <div className="space-y-1.5">
      <label htmlFor={`look-${name}`} className={labelText}>
        {label}
      </label>
      <div className="flex items-center gap-2">
        <input
          type="color"
          aria-label={`${label}: pick a colour`}
          value={(ok ?? fallback).toLowerCase()}
          onChange={(e) => onChange(e.target.value.toUpperCase())}
          className="h-10 w-12 shrink-0 cursor-pointer rounded-lg border border-line bg-card p-1"
        />
        <input
          id={`look-${name}`}
          name={name}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={`${fallback} (built-in)`}
          maxLength={7}
          spellCheck={false}
          aria-invalid={wrong}
          className={`${field} min-w-0 font-mono`}
        />
        {value ? (
          <button type="button" onClick={() => onChange("")} className="touch-h shrink-0 text-xs text-accent hover:underline">
            Reset
          </button>
        ) : null}
      </div>
      {wrong ? <p className="text-[11px] text-danger">Use a code with 6 letters or digits, like #0B1F3A.</p> : null}
    </div>
  );
}

export function ImageLook({ slug, look, imagePreference, onAllowAi }: {
  slug: string;
  look: Look;
  /** "Pictures inside the post": "stock_only" also blocks AI for the featured picture. */
  imagePreference: string;
  onAllowAi: () => void;
}) {
  const [background, setBackground] = useState(s(look.background, "ai"));
  const [size, setSize] = useState(s(look.image_size));
  const [style, setStyle] = useState(s(look.look_style));
  const [base, setBase] = useState(s(look.look_base_color));
  const [accent, setAccent] = useState(s(look.look_accent_color));
  const [notes, setNotes] = useState(s(look.look_notes));
  const [avoid, setAvoid] = useState(s(look.look_avoid));
  const [overlay, setOverlay] = useState(s(look.text_overlay, "off"));
  const [position, setPosition] = useState(s(look.overlay_position, "bottom"));
  const [textSource, setTextSource] = useState(s(look.overlay_text_source, "hook"));
  const [textColor, setTextColor] = useState(
    s(look.overlay_text_color, look.overlay_text_from || look.overlay_text_to ? "gradient" : "auto"),
  );
  const [from, setFrom] = useState(s(look.overlay_text_from));
  const [to, setTo] = useState(s(look.overlay_text_to));
  const [scrimOn, setScrimOn] = useState(String(look.overlay_scrim ?? "").toLowerCase() !== "off");
  const [scrim, setScrim] = useState(
    ["", "off", "none"].includes(String(look.overlay_scrim ?? "").toLowerCase()) ? "" : s(look.overlay_scrim),
  );

  // Exactly what the form would save: sent for the test picture, and compared to tell when that picture is old.
  const fields: Record<string, string> = {
    image_preference: imagePreference,
    background,
    image_size: size,
    look_style: style,
    look_base_color: base,
    look_accent_color: accent,
    look_notes: notes,
    look_avoid: avoid,
    text_overlay: overlay,
    overlay_position: position,
    overlay_text_source: textSource,
    overlay_text_color: textColor,
    overlay_text_from: from,
    overlay_text_to: to,
    overlay_scrim_on: scrimOn ? "1" : "",
    overlay_scrim: scrim,
  };
  const signature = JSON.stringify(fields);
  const blocked = background === "ai" && imagePreference === "stock_only";

  const [testTitle, setTestTitle] = useState("");
  const [made, setMade] = useState<{ preview: ImagePreview; signature: string } | null>(null);
  const [showReal, setShowReal] = useState(false);
  const [error, setError] = useState("");
  const [isMaking, startMaking] = useTransition();
  const makePicture = () => {
    setError("");
    startMaking(async () => {
      const result = await previewImageAction(slug, testTitle, fields);
      if (result.preview) {
        setMade({ preview: result.preview, signature });
        setShowReal(true);
      } else setError(result.err ?? "The picture could not be made.");
    });
  };
  const real = showReal && made ? made : null;
  const outdated = real !== null && real.signature !== signature;

  const darkText = textColor === "black";
  const fade = normalizeHex(scrim) ?? (darkText ? "#FFFFFF" : "#050B16");
  const plain = darkText ? "#0A0A0A" : "#FFFFFF";
  const fillFrom = textColor === "gradient" ? (normalizeHex(from) ?? "#FFFFFF") : plain;
  const fillTo = textColor === "gradient" ? (normalizeHex(to) ?? "#BAE6FD") : plain;
  const place = position === "top" ? "items-start" : position === "center" ? "items-center" : "items-end";
  const fadeImage =
    position === "top"
      ? `linear-gradient(to bottom, ${fade}d1, transparent 60%)`
      : position === "center"
        ? `linear-gradient(to bottom, transparent, ${fade}9e 50%, transparent)`
        : `linear-gradient(to top, ${fade}d1, transparent 60%)`;

  const ratio = SKETCH_RATIO[size] ?? "16 / 9";
  const [rw, rh] = ratio.split(" / ").map(Number);
  const frame = { aspectRatio: ratio, maxWidth: `calc(26rem * ${rw} / ${rh})` };

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      {/* Preview: first on a phone, on the right and always in view on a wide screen. */}
      <div className="space-y-3 lg:sticky lg:top-20 lg:order-2">
        <div className="flex items-center justify-between gap-2">
          <span className={labelText}>{real ? "Real test picture" : "Sketch"}</span>
          {made ? (
            <button type="button" onClick={() => setShowReal(!showReal)} className="touch-h text-xs text-accent hover:underline">
              {showReal ? "Show the sketch" : "Show the real picture"}
            </button>
          ) : null}
        </div>

        <div className="relative mx-auto w-full overflow-hidden rounded-xl border border-line bg-surface" style={frame}>
          {real ? (
            // eslint-disable-next-line @next/next/no-img-element -- a data URL made a moment ago
            <img
              src={real.preview.image}
              alt={`Test picture for "${real.preview.title}"`}
              className="absolute inset-0 h-full w-full object-contain"
            />
          ) : (
            <>
              <ImageSketch background={background} look={style} base={base} accent={accent} />
              {overlay === "title" ? (
                <div className={`absolute inset-0 flex ${place}`} style={{ containerType: "inline-size" }}>
                  {scrimOn ? <span aria-hidden className="absolute inset-0" style={{ background: fadeImage }} /> : null}
                  <span
                    className="relative w-full px-[7%] py-[6%] text-center font-extrabold leading-tight"
                    style={{
                      fontSize: textSource === "title" ? "6cqw" : "7.5cqw",
                      backgroundImage: `linear-gradient(90deg, ${fillFrom}, ${fillTo})`,
                      WebkitBackgroundClip: "text",
                      backgroundClip: "text",
                      color: "transparent",
                      filter: darkText ? undefined : "drop-shadow(0 1px 2px rgba(0,0,0,.5))",
                    }}
                  >
                    {textSource === "title" ? "How to write blog posts that actually rank in search" : "Rank higher, write less"}
                  </span>
                </div>
              ) : null}
            </>
          )}
          {isMaking ? (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-black/60 text-sm text-white">
              <Loader2 className="h-6 w-6 animate-spin" aria-hidden />
              Making the picture, up to a minute
            </div>
          ) : null}
        </div>

        <p className="text-xs text-ink-faint" aria-live="polite">
          {outdated
            ? "You changed the settings after this picture was made. Make a new one to see the change."
            : real
              ? `Made for "${real.preview.title}", ${real.preview.width} × ${real.preview.height}. ${real.preview.left_today} test pictures left today.`
              : "A drawing of the layout, colours and style. Make a real picture to see the actual result."}
        </p>

        <div className="space-y-2 rounded-xl border border-line bg-surface/30 p-3">
          <label className={labelText} htmlFor="look-test-title">
            Post title to test with (optional)
          </label>
          <input
            id="look-test-title"
            value={testTitle}
            onChange={(e) => setTestTitle(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== "Enter") return;
              e.preventDefault(); // Enter here must not save the settings form
              if (!isMaking && !blocked) makePicture();
            }}
            maxLength={200}
            placeholder="Empty = your latest article"
            className={field}
          />
          <button
            type="button"
            onClick={makePicture}
            disabled={isMaking || blocked}
            className="touch-h inline-flex w-full items-center justify-center gap-2 rounded-lg border border-accent px-3 py-2 text-sm font-semibold text-accent hover:bg-accent/10 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isMaking ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <ImageIcon className="h-4 w-4" aria-hidden />}
            {isMaking ? "Making the picture…" : made ? "Make another test picture" : "Make a real test picture"}
          </button>
          {error ? (
            <p role="alert" className="text-xs text-danger">
              {error}
            </p>
          ) : (
            <p className="text-[11px] text-ink-faint">Uses what is on screen now, saved or not. It is not added to any article.</p>
          )}
        </div>
      </div>

      <div className="min-w-0 space-y-6 lg:order-1">
        <fieldset className="space-y-2">
          <legend className={`${labelText} mb-2`}>What the picture is made from</legend>
          <div className="grid gap-2">
            {BACKGROUND_OPTIONS.map((o) => (
              <label key={o.value} className={`flex items-start gap-3 p-3 ${card(background === o.value)}`}>
                <input
                  type="radio"
                  name="background"
                  value={o.value}
                  checked={background === o.value}
                  onChange={() => setBackground(o.value)}
                  className="mt-0.5 h-4 w-4 shrink-0 accent-accent"
                />
                <span>
                  <span className="block text-sm font-semibold text-ink">{o.label}</span>
                  <span className="block text-xs text-ink-faint">{o.hint}</span>
                </span>
              </label>
            ))}
          </div>
          {blocked ? (
            <div role="alert" className="flex items-start gap-2 rounded-lg border border-gold/40 bg-gold/10 p-3 text-xs text-ink">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-gold" aria-hidden />
              <span>
                Posts would get no featured picture: &quot;Stock photos only&quot; below also blocks AI here. Choose a stock
                photo or gradient, or{" "}
                <button type="button" onClick={onAllowAi} className="font-semibold text-accent underline">
                  allow AI pictures
                </button>
                .
              </span>
            </div>
          ) : null}
        </fieldset>

        {background === "ai" ? (
          <fieldset>
            <legend className={`${labelText} mb-2`}>Style</legend>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {STYLE_OPTIONS.map((o) => (
                <label key={o.value} title={o.hint} className={`overflow-hidden ${card(style === o.value)}`}>
                  <input
                    type="radio"
                    name="look_style"
                    value={o.value}
                    checked={style === o.value}
                    onChange={() => setStyle(o.value)}
                    className="sr-only"
                  />
                  <span className="relative block aspect-[16/10]">
                    <ImageSketch background="ai" look={o.value} base={base} accent={accent} />
                  </span>
                  <span className={`block px-2 py-1.5 text-xs font-semibold ${style === o.value ? "text-accent" : "text-ink"}`}>
                    {o.label}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
        ) : null}

        <div className="space-y-2">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
            <Color name="look_base_color" label="Main colour" value={base} onChange={setBase} fallback="#0B1F3A" />
            <Color name="look_accent_color" label="Accent colour" value={accent} onChange={setAccent} fallback="#2563EB" />
          </div>
          <p className="text-xs text-ink-faint">
            {background === "gradient"
              ? "The gradient blends these two colours."
              : background === "stock"
                ? "Stock photos keep their own colours. These are used only when no photo fits and AI steps in."
                : "The AI is asked to use these colours."}
          </p>
        </div>

        <label className="block space-y-1.5">
          <span className={labelText}>Size</span>
          <select name="image_size" value={size} onChange={(e) => setSize(e.target.value)} className={field}>
            {SIZE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
                {o.hint ? ` · ${o.hint}` : ""}
              </option>
            ))}
          </select>
        </label>

        {background === "ai" ? (
          <>
            <label className="block space-y-1.5">
              <span className="flex items-baseline justify-between gap-2">
                <span className={labelText}>Describe the look you want (optional)</span>
                <span className="font-mono text-[11px] text-ink-faint">{notes.length} / {NOTES_MAX}</span>
              </span>
              <textarea
                name="look_notes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={7}
                maxLength={NOTES_MAX}
                placeholder="For example: a bright modern office, warm morning light, one clear object in front, lots of empty space around it, friendly and calm."
                className={`${field} resize-y leading-relaxed`}
              />
            </label>
            <label className="block space-y-1.5">
              <span className={labelText}>Keep out of the picture (optional)</span>
              <textarea
                name="look_avoid"
                value={avoid}
                onChange={(e) => setAvoid(e.target.value)}
                rows={3}
                maxLength={AVOID_MAX}
                placeholder="For example: people, robots, glowing brains, logos"
                className={`${field} resize-y leading-relaxed`}
              />
            </label>
          </>
        ) : null}

        <div className="space-y-4 border-t border-line/60 pt-5">
          <fieldset>
            <legend className={`${labelText} mb-2`}>Headline on the picture</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {[
                { value: "off", label: "No headline", hint: "A picture only" },
                { value: "title", label: "Add a headline", hint: "Written by us on top, so never misspelled" },
              ].map((o) => (
                <label key={o.value} className={`flex items-start gap-3 p-3 ${card(overlay === o.value)}`}>
                  <input
                    type="radio"
                    name="text_overlay"
                    value={o.value}
                    checked={overlay === o.value}
                    onChange={() => setOverlay(o.value)}
                    className="mt-0.5 h-4 w-4 shrink-0 accent-accent"
                  />
                  <span>
                    <span className="block text-sm font-semibold text-ink">{o.label}</span>
                    <span className="block text-xs text-ink-faint">{o.hint}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          {overlay === "title" ? (
            <div className="space-y-4">
              <label className="block space-y-1.5">
                <span className={labelText}>What it says</span>
                <select name="overlay_text_source" value={textSource} onChange={(e) => setTextSource(e.target.value)} className={field}>
                  {TEXT_SOURCE_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                      {o.hint ? ` · ${o.hint}` : ""}
                    </option>
                  ))}
                </select>
              </label>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="block space-y-1.5">
                  <span className={labelText}>Where</span>
                  <select name="overlay_position" value={position} onChange={(e) => setPosition(e.target.value)} className={field}>
                    {POSITION_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block space-y-1.5">
                  <span className={labelText}>Text colour</span>
                  <select name="overlay_text_color" value={textColor} onChange={(e) => setTextColor(e.target.value)} className={field}>
                    {TEXT_COLOR_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label} · {o.hint}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              {textColor === "gradient" ? (
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
                  <Color name="overlay_text_from" label="Text colour, left" value={from} onChange={setFrom} fallback="#FFFFFF" />
                  <Color name="overlay_text_to" label="Text colour, right" value={to} onChange={setTo} fallback="#BAE6FD" />
                </div>
              ) : null}
              {/* A clear checkbox sends nothing, so the choice travels in a hidden field ("" = off). */}
              <input type="hidden" name="overlay_scrim_on" value={scrimOn ? "1" : ""} />
              <label className="touch-h flex items-center gap-2 text-sm text-ink">
                <input
                  type="checkbox"
                  checked={scrimOn}
                  onChange={(e) => setScrimOn(e.target.checked)}
                  className="h-4 w-4 rounded accent-accent"
                />
                Soft fade behind the text, so it is easy to read
              </label>
              {scrimOn ? (
                <Color
                  name="overlay_scrim"
                  label="Fade colour"
                  value={scrim}
                  onChange={setScrim}
                  fallback={darkText ? "#FFFFFF" : "#050B16"}
                />
              ) : null}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
