// Per-site image look: size, background, colours, style and a headline the engine draws itself.
// The engine reads these from Site.settings.image (lib/image_look.py); nothing set = the engine's built-in look.
import { formEnum, formText } from "@/lib/site-secrets";

/** Same limits as the engine (lib/image_look.py). */
export const NOTES_MAX = 1000;
export const AVOID_MAX = 500;

export interface Option {
  value: string;
  label: string;
  hint: string;
}

export const BACKGROUND_OPTIONS: readonly Option[] = [
  { value: "ai", label: "AI-generated picture", hint: "A new picture for every post, from the free Cloudflare model." },
  { value: "stock", label: "Stock photo", hint: "A Pexels photo that matches the post. No AI quota used." },
  { value: "gradient", label: "Plain gradient", hint: "Your two colours blended. Free, instant and always on brand." },
];

export const SIZE_OPTIONS: readonly Option[] = [
  { value: "", label: "Standard, 16:9 (1280 × 720)", hint: "The usual size for a blog header" },
  { value: "wide", label: "Wide, 16:9 (1600 × 900)", hint: "Blog cards and article headers" },
  { value: "social", label: "Social share, 1.91:1 (1200 × 630)", hint: "Facebook, LinkedIn and X link previews" },
  { value: "square", label: "Square, 1:1 (1080 × 1080)", hint: "Instagram feed" },
  { value: "portrait", label: "Portrait, 4:5 (1080 × 1350)", hint: "Instagram and Pinterest" },
  { value: "story", label: "Story, 9:16 (1080 × 1920)", hint: "Stories and Reels covers" },
];

export const STYLE_OPTIONS: readonly Option[] = [
  { value: "", label: "Cinematic 3D", hint: "The built-in look: dark, glowing, one strong object" },
  { value: "flat", label: "Flat illustration", hint: "Clean vector shapes, solid colours" },
  { value: "photo", label: "Photo-realistic", hint: "Natural light, real materials" },
  { value: "minimal", label: "Minimal", hint: "One simple subject, lots of space" },
  { value: "isometric", label: "Isometric", hint: "Tidy 3D-style geometry" },
  { value: "abstract", label: "Abstract", hint: "Layered shapes, gradients, texture" },
];

export const POSITION_OPTIONS: readonly Option[] = [
  { value: "bottom", label: "Bottom", hint: "" },
  { value: "center", label: "Centre", hint: "" },
  { value: "top", label: "Top", hint: "" },
];

export const TEXT_COLOR_OPTIONS: readonly Option[] = [
  { value: "auto", label: "Auto", hint: "White or black, whichever reads better on the picture" },
  { value: "white", label: "White", hint: "With a dark fade behind it" },
  { value: "black", label: "Black", hint: "With a light fade behind it" },
  { value: "gradient", label: "Gradient", hint: "Blend two colours you choose" },
];

export const TEXT_SOURCE_OPTIONS: readonly Option[] = [
  { value: "hook", label: "A short hook line, written with the post", hint: "Recommended: short and different from the heading" },
  { value: "title", label: "The full post title", hint: "Long, and repeats the heading on the page" },
];

const values = (o: readonly Option[]) => o.map((x) => x.value).filter(Boolean);
const BACKGROUNDS = values(BACKGROUND_OPTIONS);
const SIZES = values(SIZE_OPTIONS);
const STYLES = values(STYLE_OPTIONS);
const POSITIONS = values(POSITION_OPTIONS);
const TEXT_COLORS = values(TEXT_COLOR_OPTIONS);
const TEXT_SOURCES = values(TEXT_SOURCE_OPTIONS);

/** "#RRGGBB" (upper case) from "#abc123" / "abc123", or null when it isn't a 6-digit hex colour. */
export function normalizeHex(v: string | undefined | null): string | null {
  const m = /^#?([0-9a-f]{6})$/i.exec((v ?? "").trim());
  return m ? "#" + m[1].toUpperCase() : null;
}

type FormLike = Parameters<typeof formText>[0];

/** undefined = field not on the form (keep what is stored); null = blank/invalid (remove, use the default). */
function hex(fd: FormLike, name: string): string | null | undefined {
  const v = formText(fd, name);
  return v === undefined ? undefined : normalizeHex(v);
}
function text(fd: FormLike, name: string, max: number): string | null | undefined {
  const v = formText(fd, name);
  return v === undefined ? undefined : v === "" ? null : v.slice(0, max);
}
/** A select where the empty choice means "engine default" (removes the value). */
function choice(fd: FormLike, name: string, allowed: readonly string[]): string | null | undefined {
  const v = formText(fd, name);
  if (v === undefined) return undefined;
  return v === "" ? null : formEnum(fd, name, allowed);
}

/** The image-look fields of the site settings form, ready for mergeGroup. */
export function imageLookSettings(fd: FormLike): Record<string, string | null | undefined> {
  const scrimOn = fd.has("overlay_scrim_on") ? formText(fd, "overlay_scrim_on") === "1" : undefined;
  return {
    background: formEnum(fd, "background", BACKGROUNDS),
    image_size: choice(fd, "image_size", SIZES),
    look_style: choice(fd, "look_style", STYLES),
    look_base_color: hex(fd, "look_base_color"),
    look_accent_color: hex(fd, "look_accent_color"),
    look_notes: text(fd, "look_notes", NOTES_MAX),
    look_avoid: text(fd, "look_avoid", AVOID_MAX),
    text_overlay: formEnum(fd, "text_overlay", ["off", "title"] as const),
    overlay_position: formEnum(fd, "overlay_position", POSITIONS),
    overlay_text_source: formEnum(fd, "overlay_text_source", TEXT_SOURCES),
    overlay_text_color: formEnum(fd, "overlay_text_color", TEXT_COLORS),
    overlay_text_from: hex(fd, "overlay_text_from"),
    overlay_text_to: hex(fd, "overlay_text_to"),
    // "off" switches the dark fade behind the text off; a colour (or the default) keeps it on.
    overlay_scrim: scrimOn === undefined ? undefined : scrimOn ? hex(fd, "overlay_scrim") : "off",
  };
}
