// Static accessibility guard for form controls (CON-14): every <input>, <select> and <textarea>
// rendered by the console must have a programmatic label — aria-label/aria-labelledby, a matching
// htmlFor on the same id, or be wrapped in a <label>. A real screen-reader pass is still manual;
// this test catches regressions in the part that can be checked mechanically.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const CONSOLE_ROOT = fileURLToPath(new URL("..", import.meta.url));

function tsxFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...tsxFiles(full));
    else if (entry.isFile() && entry.name.endsWith(".tsx")) out.push(full);
  }
  return out.sort();
}

/** Read a JSX attribute value starting at `start`: a quoted string or a balanced `{...}` expression. */
function readValue(s: string, start: number): string | null {
  const first = s[start];
  if (first === '"' || first === "'") {
    const end = s.indexOf(first, start + 1);
    return end === -1 ? null : s.slice(start, end + 1);
  }
  if (first === "{") {
    let depth = 0;
    let quote: string | null = null;
    for (let i = start; i < s.length; i++) {
      const c = s[i];
      if (quote) {
        if (c === quote && s[i - 1] !== "\\") quote = null;
        continue;
      }
      if (c === '"' || c === "'" || c === "`") quote = c;
      else if (c === "{") depth++;
      else if (c === "}") {
        depth--;
        if (depth === 0) return s.slice(start, i + 1);
      }
    }
  }
  return null;
}

/** Index just past the `>` of a JSX opening tag starting at `start`, respecting strings and braces. */
function tagEnd(text: string, start: number): number {
  let depth = 0;
  let quote: string | null = null;
  for (let i = start; i < text.length; i++) {
    const c = text[i];
    if (quote) {
      if (c === quote && text[i - 1] !== "\\") quote = null;
      continue;
    }
    if (c === '"' || c === "'" || c === "`") quote = c;
    else if (c === "{" || c === "(" || c === "[") depth++;
    else if (c === "}" || c === ")" || c === "]") depth--;
    else if (c === ">" && depth <= 0) return i + 1;
  }
  return -1;
}

function attrRaw(attrs: string, name: string): string | null {
  const m = new RegExp(`\\b${name}\\s*=\\s*`).exec(attrs);
  if (!m) return null;
  return readValue(attrs, m.index + m[0].length);
}

const norm = (v: string) => v.replace(/\s+/g, "");

/** Plain text of an attribute value: `"x"`, `'x'`, `` {`x`} `` or `{"x"}` → `x`. */
function literalOf(raw: string): string | null {
  const quoted = /^(["'`])([\s\S]*)\1$/.exec(raw);
  if (quoted) return quoted[2];
  const braced = /^\{\s*(["'`])([\s\S]*)\1\s*\}$/.exec(raw);
  if (braced) return braced[2];
  return null;
}

function hasMatchingHtmlFor(text: string, idRaw: string): boolean {
  const id = norm(idRaw);
  const lit = literalOf(idRaw);
  for (const m of text.matchAll(/\bhtmlFor\s*=\s*/g)) {
    const raw = readValue(text, m.index! + m[0].length);
    if (raw === null) continue;
    if (norm(raw) === id) return true;
    if (lit !== null && literalOf(raw) === lit) return true;
  }
  return false;
}

const SKIP_INPUT_TYPES = new Set(["hidden", "submit", "reset", "button", "image"]);
const CONTROL_RE = /<(input|select|textarea)\b/g;

test("every form control has a programmatic label", () => {
  const roots = [join(CONSOLE_ROOT, "app"), join(CONSOLE_ROOT, "components")];
  const files = roots.flatMap((dir) => tsxFiles(dir));
  const violations: string[] = [];
  let checked = 0;

  for (const file of files) {
    const text = readFileSync(file, "utf8");
    for (const m of text.matchAll(CONTROL_RE)) {
      const tag = m[1];
      const start = m.index!;
      const end = tagEnd(text, start + m[0].length);
      if (end === -1) continue;
      const attrs = text.slice(start + m[0].length, end - 1);

      if (tag === "input" && SKIP_INPUT_TYPES.has((/type\s*=\s*["']?([\w-]+)/.exec(attrs)?.[1] ?? "text").toLowerCase())) {
        continue;
      }
      checked++;

      if (/\baria-label(?:ledby)?\s*=/.test(attrs)) continue;

      const idRaw = attrRaw(attrs, "id");
      if (idRaw !== null && hasMatchingHtmlFor(text, idRaw)) continue;

      const before = text.slice(0, start);
      const lastOpen = before.lastIndexOf("<label");
      const lastClose = before.lastIndexOf("</label>");
      if (lastOpen !== -1 && lastOpen > lastClose) continue;

      const line = before.split("\n").length;
      violations.push(`${relative(CONSOLE_ROOT, file)}:${line} <${tag}> has no label`);
    }
  }

  assert.ok(checked > 50, `expected to scan the console forms, found only ${checked} controls`);
  assert.deepEqual(violations, [], `unlabeled form controls:\n${violations.join("\n")}`);
});
