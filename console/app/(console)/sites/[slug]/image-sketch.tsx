// A drawn sketch of the featured picture: reacts to every setting at once, before any real picture is made.
// Each style has its own small scene in the chosen colours, so "Isometric" and "Photo" do not look the same.
import { useId } from "react";
import { normalizeHex } from "@/lib/image-look";

export const SKETCH_RATIO: Record<string, string> = {
  "": "16 / 9",
  wide: "16 / 9",
  social: "1200 / 630",
  square: "1 / 1",
  portrait: "4 / 5",
  story: "9 / 16",
};

/** Blend two #RRGGBB colours; amount 0 = first, 1 = second. */
function mix(from: string, to: string, amount: number): string {
  const part = (hex: string, i: number) => parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16);
  return (
    "#" +
    [0, 1, 2]
      .map((i) => Math.round(part(from, i) + (part(to, i) - part(from, i)) * amount).toString(16).padStart(2, "0"))
      .join("")
  );
}

export function ImageSketch({ background, look, base, accent }: {
  background: string;
  look: string;
  base: string;
  accent: string;
}) {
  const id = useId().replace(/[^a-zA-Z0-9]/g, "");
  const b = normalizeHex(base) ?? (background === "ai" && look ? "#1E3A5F" : "#0B1F3A");
  const a = normalizeHex(accent) ?? (background === "ai" && !look ? "#22D3EE" : "#2563EB");
  const white = "#FFFFFF";
  const black = "#000000";
  const bg = `url(#${id}-bg)`;

  let from = b;
  let to = mix(b, a, 0.55);
  let scene;
  if (background === "gradient") {
    to = a;
    scene = null;
  } else if (background === "stock") {
    from = "#CBD5E1";
    to = "#94A3B8";
    scene = (
      <>
        <circle cx="236" cy="54" r="20" fill="#F8FAFC" />
        <path d="M0 200 L0 146 L72 84 L128 138 L186 74 L320 168 L320 200 Z" fill="#64748B" />
        <path d="M0 200 L0 172 L98 130 L178 176 L250 142 L320 180 L320 200 Z" fill="#475569" />
      </>
    );
  } else if (look === "flat") {
    from = to = mix(b, white, 0.86);
    scene = (
      <>
        <circle cx="236" cy="70" r="46" fill={mix(a, white, 0.6)} />
        <rect x="76" y="56" width="136" height="92" rx="10" fill={b} />
        <rect x="86" y="66" width="116" height="66" rx="5" fill={white} />
        <rect x="96" y="100" width="16" height="24" fill={mix(a, white, 0.35)} />
        <rect x="118" y="88" width="16" height="36" fill={a} />
        <rect x="140" y="76" width="16" height="48" fill={b} />
        <rect x="58" y="148" width="172" height="12" rx="6" fill={mix(b, black, 0.25)} />
        <circle cx="236" cy="104" r="13" fill={mix(a, black, 0.15)} />
        <path d="M212 160 q4 -40 24 -40 q20 0 24 40 Z" fill={a} />
      </>
    );
  } else if (look === "photo") {
    from = mix(b, white, 0.55);
    to = mix(b, black, 0.15);
    scene = (
      <>
        <g filter={`url(#${id}-blur)`}>
          <rect x="20" y="0" width="70" height="120" fill={mix(b, white, 0.8)} />
          <rect x="104" y="0" width="70" height="120" fill={mix(b, white, 0.72)} />
          <circle cx="250" cy="60" r="34" fill={mix(a, white, 0.45)} />
        </g>
        <rect y="142" width="320" height="58" fill="#6B4A32" />
        <rect y="142" width="320" height="5" fill="#8A6548" />
        <path d="M112 142 L122 82 h82 l10 60 Z" fill="#1F2937" />
        <path d="M127 88 h72 l7 48 h-86 Z" fill={mix(a, white, 0.7)} />
        <rect x="236" y="112" width="26" height="32" rx="4" fill={a} />
        <ellipse cx="249" cy="112" rx="13" ry="4" fill={mix(a, black, 0.4)} />
        <ellipse cx="166" cy="150" rx="76" ry="6" fill={black} opacity="0.22" filter={`url(#${id}-soft)`} />
      </>
    );
  } else if (look === "minimal") {
    from = to = mix(b, white, 0.92);
    scene = (
      <>
        <circle cx="160" cy="94" r="38" fill={a} />
        <rect x="100" y="144" width="120" height="3" rx="1.5" fill={b} />
      </>
    );
  } else if (look === "isometric") {
    from = to = mix(b, white, 0.8);
    const cube = (x: number, y: number, s: number, c: string) => (
      <g key={`${x}-${y}`}>
        <path d={`M${x} ${y} l${s} ${s / 2} l${-s} ${s / 2} l${-s} ${-s / 2} Z`} fill={mix(c, white, 0.35)} />
        <path d={`M${x - s} ${y + s / 2} l${s} ${s / 2} v${s} l${-s} ${-s / 2} Z`} fill={c} />
        <path d={`M${x + s} ${y + s / 2} l${-s} ${s / 2} v${s} l${s} ${-s / 2} Z`} fill={mix(c, black, 0.28)} />
      </g>
    );
    scene = (
      <>
        <path d="M160 72 L282 133 L160 194 L38 133 Z" fill={mix(b, white, 0.62)} />
        {[cube(160, 52, 30, a), cube(104, 88, 24, b), cube(218, 90, 24, mix(b, a, 0.5)), cube(160, 118, 22, b)]}
      </>
    );
  } else if (look === "abstract") {
    scene = (
      <>
        <circle cx="86" cy="62" r="78" fill={a} opacity="0.55" />
        <circle cx="244" cy="146" r="92" fill={mix(a, white, 0.45)} opacity="0.45" />
        <path d="M0 128 C70 70 128 178 204 108 S320 82 320 60 V200 H0 Z" fill={mix(b, black, 0.2)} opacity="0.6" />
        <path d="M0 158 C80 104 150 204 226 142 S320 122 320 104" fill="none" stroke={white} strokeOpacity="0.5" strokeWidth="2" />
      </>
    );
  } else {
    // The built-in look: dark, 3D, lit from behind.
    from = mix(b, black, 0.45);
    to = b;
    scene = (
      <>
        <ellipse cx="160" cy="92" rx="118" ry="82" fill={`url(#${id}-glow)`} />
        <path d="M40 158 h240 l40 42 H0 Z" fill={mix(b, a, 0.18)} opacity="0.7" />
        <path d="M112 74 l48 -24 l48 24 v52 l-48 24 l-48 -24 Z" fill={mix(b, a, 0.25)} />
        <path d="M112 74 l48 24 v52 l-48 -24 Z" fill={mix(b, a, 0.4)} />
        <path d="M208 74 l-48 24 v52 l48 -24 Z" fill={mix(b, black, 0.15)} />
        <path d="M112 74 l48 -24 l48 24 l-48 24 Z" fill={mix(a, white, 0.25)} />
        <path d="M112 74 l48 24 l48 -24 M160 98 v52" fill="none" stroke={mix(a, white, 0.55)} strokeWidth="1.5" />
        <circle cx="66" cy="62" r="5" fill="#A78BFA" />
        <circle cx="258" cy="48" r="4" fill="#FBBF24" />
        <circle cx="272" cy="112" r="3" fill={a} />
      </>
    );
  }

  return (
    <svg viewBox="0 0 320 200" preserveAspectRatio="xMidYMid slice" className="absolute inset-0 h-full w-full" aria-hidden>
      <defs>
        <linearGradient id={`${id}-bg`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={from} />
          <stop offset="1" stopColor={to} />
        </linearGradient>
        <radialGradient id={`${id}-glow`}>
          <stop offset="0" stopColor={a} stopOpacity="0.75" />
          <stop offset="1" stopColor={a} stopOpacity="0" />
        </radialGradient>
        <filter id={`${id}-blur`}><feGaussianBlur stdDeviation="9" /></filter>
        <filter id={`${id}-soft`}><feGaussianBlur stdDeviation="4" /></filter>
      </defs>
      <rect x="-320" y="-400" width="960" height="1000" fill={bg} />
      {scene}
    </svg>
  );
}
