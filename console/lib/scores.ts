// Pure (no React) score helpers shared by the article detail page, the
// articles table, and the Insights quality panel. Kept JSX-free so the
// console's node-based tests can import it via --experimental-strip-types.
//
// The engine stores scores in meta["scores"] in one of several shapes:
//   {"quality": 94.0}                 (legacy / sheet-backfilled)
//   {"overall": 94.0, "sub_scores": {...}}  (eval-gated runs)
//   {"overall": 94.0, "accuracy": 96, ...}  (flat sub-scores)
// All three must resolve to the same overall number (UX-03).

export type RawScores = Record<string, unknown> | null | undefined;

export interface NormalizedScores {
  overall: number | null;
  subScores: Record<string, number>;
  hasSubScores: boolean;
  raw: Record<string, unknown>;
}

const SUB_KEYS = ["accuracy", "depth", "seo", "voice", "originality", "citability"] as const;

export function normalizeScores(raw: RawScores): NormalizedScores {
  const r: Record<string, unknown> =
    raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
  const sub = r.sub_scores && typeof r.sub_scores === "object"
    ? (r.sub_scores as Record<string, unknown>)
    : {};
  let overall: number | null = null;
  const candidates = [r.overall, r.quality, sub.overall, sub.quality];
  for (const c of candidates) {
    if (typeof c === "number" && Number.isFinite(c)) { overall = c; break; }
    if (typeof c === "string" && Number.isFinite(Number(c))) { overall = Number(c); break; }
  }
  const subs: Record<string, number> = {};
  for (const k of SUB_KEYS) {
    const v = (typeof r[k] === "number" ? r[k] : sub[k]);
    if (typeof v === "number" && Number.isFinite(v)) subs[k] = v;
  }
  return { overall, subScores: subs, hasSubScores: Object.keys(subs).length === SUB_KEYS.length, raw: r };
}

// Mirror of lib/eval_gate.py. Keep these in step with the engine: PUBLISH_THRESHOLD, SUB_SCORE_FLOOR and the
// SEO-09 cap (the overall the gate uses is the evaluator's own figure capped at mean(sub-scores) + tolerance,
// EVAL_OVERALL_TOLERANCE, default 5). Without the cap the console called a draft "gate clear" that the engine
// then refused: sub-scores averaging 82 with a self-reported 95 overall.
export const PUBLISH_THRESHOLD = 90;
export const SUB_SCORE_FLOOR = 80;
export const OVERALL_TOLERANCE = 5;

/** The overall the engine gate uses: capped at mean(sub-scores)+tolerance when all six are recorded. */
export function effectiveOverall(
  overall: number | null,
  subs: Record<string, number>,
  tolerance: number = OVERALL_TOLERANCE,
): number | null {
  if (overall === null) return null;
  const vals = SUB_KEYS.map((k) => subs[k]);
  if (vals.some((v) => typeof v !== "number" || !Number.isFinite(v))) return overall;
  const mean = Math.round(vals.reduce((a, b) => a + b, 0) / vals.length);
  return Math.min(Math.trunc(overall), mean + tolerance);
}

export interface EvalVerdict {
  /** true only when every check ran and passed (overall present, all six sub-scores present and clear). */
  pass: boolean;
  /** The overall the gate compared (capped), or null when no score was recorded. */
  effective: number | null;
  /** Human-readable reasons, same wording style as the engine. */
  failures: string[];
}

export function evalVerdict(overall: number | null, subs: Record<string, number>): EvalVerdict {
  const effective = effectiveOverall(overall, subs);
  const failures: string[] = [];
  if (effective !== null && overall !== null && effective < PUBLISH_THRESHOLD) {
    failures.push(
      effective < overall
        ? `overall ${effective} < ${PUBLISH_THRESHOLD} (reported ${overall}, capped by the sub-score average)`
        : `overall ${effective} < ${PUBLISH_THRESHOLD}`,
    );
  }
  for (const k of SUB_KEYS) {
    const v = subs[k];
    if (typeof v === "number" && v < SUB_SCORE_FLOOR) failures.push(`${k} ${v} < floor ${SUB_SCORE_FLOOR}`);
  }
  const allSubs = SUB_KEYS.every((k) => typeof subs[k] === "number");
  return { pass: effective !== null && allSubs && failures.length === 0, effective, failures };
}

export function qualityLabel(s: NormalizedScores, status: string): string {
  if (s.overall === null) {
    return status === "published" || status === "approved"
      ? "Not scored (legacy run)"
      : "Not scored";
  }
  if (!s.hasSubScores) {
    return `${Math.round(s.overall)}/100 · sub-scores not recorded`;
  }
  return `${Math.round(s.overall)}/100 · ${evalVerdict(s.overall, s.subScores).pass ? "gate clear" : "below gate"}`;
}

export function scoreBand(value: number): "pass" | "warn" | "fail" {
  if (value >= 90) return "pass";
  if (value >= 75) return "warn";
  return "fail";
}

export function gateStatus(overall: number | null, subs: Record<string, number>): "clear" | "not_clear" | "unknown" {
  if (overall === null) return "unknown";
  const v = evalVerdict(overall, subs);
  if (v.failures.length > 0) return "not_clear";
  return "clear";
}
