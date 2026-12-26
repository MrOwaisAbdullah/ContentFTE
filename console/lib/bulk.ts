// Doing one thing to many rows: the engine answers per item, long lists go in parts, and the outcome is told in plain
// words. Pure (no React, no engine imports) so the node test suite can import it.

export interface BulkItem {
  id: number;
  label: string;
  ok: boolean;
  status?: string;
  /** Why nothing happened to this one. */
  problem?: string;
  /** Worth knowing although it worked. */
  note?: string;
  /** What the quality check found, in the engine's words (lib/gate-words.ts explains them). */
  blocking?: string[];
  /** The page or topic that already covers a new topic. */
  covered_by?: string;
}

export interface BulkAnswer {
  done: number;
  failed: number;
  results: BulkItem[];
  /** The whole request was refused: nothing was changed. */
  error?: string;
}

export const REASON_MIN = 5;
export const REASON_MAX = 600;

export function parts<T>(items: readonly T[], size: number): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < items.length; i += Math.max(1, size)) out.push(items.slice(i, i + Math.max(1, size)));
  return out;
}

/**
 * Send `ids` in parts, one part after the other. When a part gets no answer the rest is not sent, and those items are
 * reported as not tried, so nobody has to guess what happened.
 */
export async function runInParts(
  ids: readonly number[],
  size: number,
  run: (ids: number[]) => Promise<BulkAnswer>,
  { labelOf = (id) => `#${id}`, onProgress }: { labelOf?: (id: number) => string; onProgress?: (done: number) => void } = {},
): Promise<BulkAnswer> {
  const results: BulkItem[] = [];
  const queue = parts(ids, size);
  for (let i = 0; i < queue.length; i++) {
    let answer: BulkAnswer;
    try {
      answer = await run(queue[i]);
    } catch {
      answer = { done: 0, failed: 0, results: [], error: "the engine did not answer. Reload the page to see what was done" };
    }
    if (answer.error) {
      if (!results.length && queue.length === 1) return { done: 0, failed: ids.length, results: [], error: answer.error };
      results.push(...queue[i].map((id) => ({ id, label: labelOf(id), ok: false, problem: answer.error })));
      results.push(...queue.slice(i + 1).flat().map((id) => ({ id, label: labelOf(id), ok: false, problem: "not tried" })));
      break;
    }
    results.push(...answer.results);
    onProgress?.(results.length);
  }
  const done = results.filter((r) => r.ok).length;
  return { done, failed: results.length - done, results };
}

/** "Bins", "Lids" and 3 more */
export function nameList(labels: readonly string[], max = 3): string {
  const shown = labels.slice(0, max).map((l) => `"${l}"`);
  const rest = labels.length - shown.length;
  if (rest > 0) return `${shown.join(", ")} and ${rest} more`;
  return shown.length > 1 ? `${shown.slice(0, -1).join(", ")} and ${shown[shown.length - 1]}` : (shown[0] ?? "");
}

export function count(n: number, noun: readonly [string, string]): string {
  return `${n} ${n === 1 ? noun[0] : noun[1]}`;
}

/** "3 articles approved. 2 stayed as they were." `done` is the past tense: "approved". */
export function outcome(answer: BulkAnswer, noun: readonly [string, string], done: string): string {
  if (answer.error) return `Nothing was changed: ${answer.error}.`.replace(/\.\.$/, ".");
  const left = answer.failed === 1 ? "1 stayed as it was." : `${answer.failed} stayed as they were.`;
  if (!answer.done) return answer.failed === 1 ? `Not ${done}.` : `None were ${done}. ${left}`;
  return `${count(answer.done, noun)} ${done}.${answer.failed ? ` ${left}` : ""}`;
}

/** Ids from the browser: whole positive numbers, each once, never more than the engine takes. */
export function cleanIds(raw: unknown, max = 50): number[] {
  if (!Array.isArray(raw)) return [];
  const ids = raw.filter((v): v is number => typeof v === "number" && Number.isSafeInteger(v) && v > 0);
  return [...new Set(ids)].slice(0, max);
}
