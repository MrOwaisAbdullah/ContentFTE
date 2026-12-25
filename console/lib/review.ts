/* Pure: a saved review of a draft in words the owner can use (tests/review.test.ts).
   Source: sdk/service_reviews._view, sent as `review` on GET /articles/{id} and, shorter, on each list row. */

export type ReviewVerdict = "ready" | "revise" | "needs_decision" | null;

export interface ReviewRaw {
  required?: boolean;
  state?: "none" | "current" | "stale";
  verdict?: ReviewVerdict;
  rounds_used?: number;
  overall?: number;
  scores?: Record<string, number>;
  evidence?: Record<string, { score?: number; reason?: string; quotes?: string[] }>;
  fixes?: { score?: string; observation?: string; change?: string; quote?: string }[];
  summary?: string;
  by?: string;
  kind?: string;
  at?: string;
  /** The reviewer wrote or rewrote a good part of this text itself. */
  wrote_text?: boolean;
}

/** `handover` on GET /articles/{id}: an assistant's note, and the answers it saved as the owner's own words. */
export interface Handover {
  note?: string;
  by?: string;
  at?: string;
  answers?: { question: string; answer: string; by?: string }[];
}

/** The order an owner reads them in: is it true, is it complete, is it mine. */
export const SCORE_WORDS: [string, string][] = [
  ["accuracy", "Facts"],
  ["depth", "Detail"],
  ["originality", "Something new"],
  ["voice", "Sounds like you"],
  ["seo", "Search"],
  ["citability", "Easy to quote"],
];
export const SCORE_FLOOR = 80;

export interface ReviewView {
  tone: "good" | "warn";
  headline: string;
  detail: string;
  scores: { key: string; name: string; value: number; low: boolean; reason: string; quote: string }[];
  fixes: { name: string; seen: string; change: string }[];
  summary: string;
}

const nameOfScore = (key: string) => SCORE_WORDS.find(([k]) => k === key)?.[1] ?? key;

export function reviewView(raw: ReviewRaw | null | undefined): ReviewView | null {
  if (!raw || !raw.state) return null;
  if (raw.state === "none") {
    return raw.required
      ? { tone: "warn", headline: "Not reviewed yet", detail: "This article needs a review before it can be approved.", scores: [], fixes: [], summary: "" }
      : null;
  }
  const overall = typeof raw.overall === "number" && Number.isFinite(raw.overall) ? Math.round(raw.overall) : null;
  const points = overall === null ? "" : `: ${overall} out of 100`;
  const who = raw.kind === "person" ? "a person" : raw.kind === "builtin" ? "ContentFTE's reviewer" : raw.by || "your assistant";
  const stale = raw.state === "stale";
  const rounds = raw.rounds_used ?? 0;
  const headline = stale
    ? `Reviewed before the last change${points}`
    : raw.verdict === "ready"
      ? `Ready for you${points}`
      : raw.verdict === "needs_decision"
        ? `Needs your decision${points}`
        : `Changes asked for${points}`;
  const detail = stale
    ? `The review by ${who} belongs to an older text.`
    : raw.verdict === "needs_decision"
      ? `Reviewed by ${who}. It is still below the mark after ${rounds} rounds.`
      : `Reviewed by ${who}.`;
  const own = !stale && raw.wrote_text ? " It also wrote parts of this text, so read it yourself." : "";
  const scores = SCORE_WORDS.flatMap(([key, name]) => {
    const value = raw.scores?.[key];
    if (typeof value !== "number" || !Number.isFinite(value)) return [];
    const why = raw.evidence?.[key];
    return [{ key, name, value: Math.round(value), low: value < SCORE_FLOOR, reason: why?.reason ?? "", quote: why?.quotes?.[0] ?? "" }];
  });
  const fixes = (raw.fixes ?? [])
    .filter((f) => f && (f.observation || f.change))
    .map((f) => ({ name: nameOfScore(f.score ?? ""), seen: f.observation ?? "", change: f.change ?? "" }));
  return { tone: !stale && raw.verdict === "ready" ? "good" : "warn", headline, detail: detail + own, scores, fixes, summary: raw.summary ?? "" };
}

/** The badge in the Review table. "" when the score is only the writer's own. */
export function reviewBadge(raw: Pick<ReviewRaw, "state" | "verdict" | "required"> | null | undefined): string {
  if (!raw?.state) return "";
  if (raw.state === "none") return raw.required ? "Not reviewed" : "";
  if (raw.state === "stale") return "Changed since review";
  return raw.verdict === "ready" ? "Ready for you" : raw.verdict === "needs_decision" ? "Your decision" : "Changes asked for";
}
