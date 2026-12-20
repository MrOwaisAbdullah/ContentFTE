"use client";

// Image look: size, background, colours, style and the headline the engine draws on the picture (lib/image_look.py).
import { useState } from "react";
import {
  BACKGROUND_OPTIONS,
  POSITION_OPTIONS,
  SIZE_OPTIONS,
  STYLE_OPTIONS,
  TEXT_COLOR_OPTIONS,
  TEXT_SOURCE_OPTIONS,
  normalizeHex,
} from "@/lib/image-look";

const field =
  "w-full px-3 py-2 rounded-lg border border-line bg-card text-xs text-ink focus:outline-none focus:border-accent";
const hexField = field + " font-mono";
const ratio: Record<string, string> = {
  "": "16 / 9",
  wide: "16 / 9",
  social: "1200 / 630",
  square: "1 / 1",
  portrait: "4 / 5",
  story: "9 / 16",
};

type Look = Record<string, unknown>;
const s = (v: unknown, d = "") => (typeof v === "string" && v ? v : d);

function Color({ name, label, value, onChange, placeholder }: {
  name: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
}) {
  const ok = normalizeHex(value);
  return (
    <label className="block space-y-1.5 text-xs font-semibold text-ink">
      {label}
      <span className="flex items-center gap-2">
        <span
          aria-hidden
          className="h-8 w-8 shrink-0 rounded-md border border-line"
          style={{ background: ok ?? "transparent" }}
        />
        <input
          name={name}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          maxLength={7}
          spellCheck={false}
          aria-invalid={value !== "" && !ok}
          className={hexField}
        />
      </span>
    </label>
  );
}

export function ImageLook({ look }: { look: Look }) {
  const [background, setBackground] = useState(s(look.background, "ai"));
  const [size, setSize] = useState(s(look.image_size));
  const [base, setBase] = useState(s(look.look_base_color));
  const [accent, setAccent] = useState(s(look.look_accent_color));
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

  const b = normalizeHex(base) ?? "#0B1F3A";
  const a = normalizeHex(accent) ?? "#2563EB";
  const tf = normalizeHex(from) ?? "#FFFFFF";
  const tt = normalizeHex(to) ?? "#BAE6FD";
  const darkText = textColor === "black";
  const sc = normalizeHex(scrim) ?? (darkText ? "#FFFFFF" : "#050B16");
  const fillFrom = textColor === "gradient" ? tf : darkText ? "#0A0A0A" : "#FFFFFF";
  const fillTo = textColor === "gradient" ? tt : darkText ? "#0A0A0A" : "#FFFFFF";
  const place = position === "top" ? "items-start" : position === "center" ? "items-center" : "items-end";
  const fade =
    position === "top"
      ? `linear-gradient(to bottom, ${sc}d1, transparent 60%)`
      : position === "center"
        ? `linear-gradient(to bottom, transparent, ${sc}9e 50%, transparent)`
        : `linear-gradient(to top, ${sc}d1, transparent 60%)`;

  return (
    <div className="space-y-5 rounded-xl border border-line p-3.5 bg-surface/20">
      <div>
        <h3 className="text-xs font-semibold uppercase tracking-wider text-ink">Featured image look</h3>
        <p className="text-[11px] text-ink-faint mt-1">
          What the main image of each post looks like. Leave everything as it is to keep the built-in look.
        </p>
      </div>

      <div className="grid gap-5 lg:grid-cols-[1fr_16rem]">
        <div className="space-y-5">
          <fieldset className="space-y-2">
            <legend className="text-xs font-semibold text-ink">Background</legend>
            <div role="radiogroup" className="grid gap-2 sm:grid-cols-3">
              {BACKGROUND_OPTIONS.map((o) => (
                <label
                  key={o.value}
                  className={`flex flex-col gap-1 rounded-lg border p-2.5 cursor-pointer ${
                    background === o.value ? "border-accent bg-accent/10 ring-1 ring-accent" : "border-line bg-card"
                  }`}
                >
                  <span className="flex items-center justify-between text-xs font-bold text-ink">
                    {o.label}
                    <input
                      type="radio"
                      name="background"
                      value={o.value}
                      checked={background === o.value}
                      onChange={() => setBackground(o.value)}
                      className="h-3.5 w-3.5 accent-accent"
                    />
                  </span>
                  <span className="text-[11px] leading-snug text-ink-faint">{o.hint}</span>
                </label>
              ))}
            </div>
          </fieldset>

          <label className="block space-y-1.5 text-xs font-semibold text-ink">
            Image size
            <select name="image_size" value={size} onChange={(e) => setSize(e.target.value)} className={field}>
              {SIZE_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                  {o.hint ? ` · ${o.hint}` : ""}
                </option>
              ))}
            </select>
          </label>

          <div className="grid gap-4 sm:grid-cols-2">
            <Color name="look_base_color" label="Main colour" value={base} onChange={setBase} placeholder="#0B1F3A" />
            <Color name="look_accent_color" label="Accent colour" value={accent} onChange={setAccent} placeholder="#2563EB" />
          </div>
          <p className="-mt-3 text-[11px] text-ink-faint">
            {background === "gradient"
              ? "The gradient blends these two colours."
              : "Steers the colours of the picture. Leave empty for the built-in palette."}{" "}
            Use hex codes like #0B1F3A.
          </p>

          {background === "ai" ? (
            <div className="space-y-4">
              <label className="block space-y-1.5 text-xs font-semibold text-ink">
                Style
                <select name="look_style" defaultValue={s(look.look_style)} className={field}>
                  {STYLE_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                      {o.hint ? ` · ${o.hint}` : ""}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block space-y-1.5 text-xs font-semibold text-ink">
                Extra direction (optional)
                <textarea
                  name="look_notes"
                  defaultValue={s(look.look_notes)}
                  rows={2}
                  maxLength={500}
                  placeholder="e.g. warm, friendly, hand-drawn feel"
                  className={field}
                />
              </label>
              <label className="block space-y-1.5 text-xs font-semibold text-ink">
                Keep out of the picture (optional)
                <input
                  name="look_avoid"
                  defaultValue={s(look.look_avoid)}
                  maxLength={300}
                  placeholder="e.g. people, robots, logos"
                  className={field}
                />
              </label>
            </div>
          ) : null}
        </div>

        <div className="space-y-2">
          <span className="block text-xs font-semibold text-ink">Preview</span>
          <div
            className={`relative mx-auto flex w-full overflow-hidden rounded-lg border border-line ${place}`}
            style={{
              aspectRatio: ratio[size] ?? "16 / 9",
              maxHeight: "22rem",
              background:
                background === "gradient"
                  ? `linear-gradient(135deg, ${b}, ${a})`
                  : background === "stock"
                    ? "linear-gradient(135deg,#64748b,#94a3b8)"
                    : `linear-gradient(135deg,${base ? b : "#1e3a8a"},${accent ? a : "#7c3aed"} 70%, #0ea5e9)`,
            }}
          >
            {overlay === "title" ? (
              <>
                {scrimOn ? <span aria-hidden className="absolute inset-0" style={{ background: fade }} /> : null}
                <span
                  className="relative z-10 w-full px-[7%] py-[7%] text-center text-sm font-extrabold leading-tight"
                  style={{
                    backgroundImage: `linear-gradient(90deg, ${fillFrom}, ${fillTo})`,
                    WebkitBackgroundClip: "text",
                    backgroundClip: "text",
                    color: "transparent",
                    filter: "drop-shadow(0 1px 2px rgba(0,0,0,.5))",
                  }}
                >
                  {textSource === "title" ? "How to write blog posts that actually rank in search" : "Rank higher, write less"}
                </span>
              </>
            ) : null}
          </div>
          <p className="text-[11px] text-ink-faint">
            A sketch of the layout. The real picture differs
            {background === "ai" ? ", it is drawn by the AI model" : background === "stock" ? ", it is a real photo" : ""}.
          </p>
        </div>
      </div>

      <div className="space-y-3 border-t border-line/50 pt-4">
        <label className="block space-y-1.5 text-xs font-semibold text-ink">
          Headline on the image
          <select name="text_overlay" value={overlay} onChange={(e) => setOverlay(e.target.value)} className={field}>
            <option value="off">No, a picture only</option>
            <option value="title">Yes, text drawn by us (never misspelled)</option>
          </select>
        </label>
        <p className="text-[11px] text-ink-faint">
          AI models often misspell text, so the engine never asks them to draw it. It writes the text itself, on top of
          the finished picture. With this on, the AI always uses the cheapest model.
        </p>
        {overlay === "title" ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <label className="block space-y-1.5 text-xs font-semibold text-ink sm:col-span-2 lg:col-span-3">
              What to write
              <select
                name="overlay_text_source"
                value={textSource}
                onChange={(e) => setTextSource(e.target.value)}
                className={field}
              >
                {TEXT_SOURCE_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                    {o.hint ? ` · ${o.hint}` : ""}
                  </option>
                ))}
              </select>
            </label>
            <fieldset className="space-y-2 sm:col-span-2 lg:col-span-3">
              <legend className="text-xs font-semibold text-ink">Text colour</legend>
              <div role="radiogroup" className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {TEXT_COLOR_OPTIONS.map((o) => (
                  <label
                    key={o.value}
                    className={`flex flex-col gap-0.5 rounded-lg border p-2 cursor-pointer ${
                      textColor === o.value ? "border-accent bg-accent/10 ring-1 ring-accent" : "border-line bg-card"
                    }`}
                  >
                    <span className="flex items-center justify-between text-xs font-bold text-ink">
                      {o.label}
                      <input
                        type="radio"
                        name="overlay_text_color"
                        value={o.value}
                        checked={textColor === o.value}
                        onChange={() => setTextColor(o.value)}
                        className="h-3.5 w-3.5 accent-accent"
                      />
                    </span>
                    <span className="text-[11px] leading-snug text-ink-faint">{o.hint}</span>
                  </label>
                ))}
              </div>
            </fieldset>
            <label className="block space-y-1.5 text-xs font-semibold text-ink">
              Position
              <select name="overlay_position" value={position} onChange={(e) => setPosition(e.target.value)} className={field}>
                {POSITION_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
            {textColor === "gradient" ? (
              <>
                <Color name="overlay_text_from" label="Gradient from" value={from} onChange={setFrom} placeholder="#FFFFFF" />
                <Color name="overlay_text_to" label="Gradient to" value={to} onChange={setTo} placeholder="#BAE6FD" />
              </>
            ) : null}
            <label className="flex items-center gap-2 text-xs font-semibold text-ink sm:col-span-2 lg:col-span-1">
              <input
                type="checkbox"
                name="overlay_scrim_on"
                value="1"
                checked={scrimOn}
                onChange={(e) => setScrimOn(e.target.checked)}
                className="h-3.5 w-3.5 accent-accent rounded"
              />
              Transparent fade behind the text
            </label>
            {scrimOn ? (
              <Color
                name="overlay_scrim"
                label="Fade colour (empty = opposite of the text)"
                value={scrim}
                onChange={setScrim}
                placeholder={darkText ? "#FFFFFF" : "#050B16"}
              />
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}
