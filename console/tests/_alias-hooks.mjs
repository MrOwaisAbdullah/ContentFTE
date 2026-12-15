// Test-only module resolution for the console's server-action tests (CON-15): maps the "@/..." path alias
// (tsconfig paths) to files, and extension-less relative imports to their .ts/.tsx file, so node --test can
// load the real action modules. Next-only modules are replaced with mock.module in the tests themselves.
import { statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

function asFile(base) {
  for (const c of [base, `${base}.ts`, `${base}.tsx`, path.join(base, "index.ts")]) {
    try {
      if (statSync(c).isFile()) return c;
    } catch {}
  }
  return null;
}

export async function resolve(specifier, context, next) {
  // "server-only" only marks a module as server-side for the Next bundler; under node:test it is a no-op
  if (specifier === "server-only") return { url: "data:text/javascript,export{}", shortCircuit: true };
  if (specifier.startsWith("@/")) {
    const file = asFile(path.join(ROOT, specifier.slice(2)));
    if (file) return next(pathToFileURL(file).href, context);
  }
  if ((specifier.startsWith("./") || specifier.startsWith("../")) && context.parentURL?.startsWith("file:")) {
    const parent = path.dirname(fileURLToPath(context.parentURL));
    if (!path.extname(specifier)) {
      const file = asFile(path.resolve(parent, specifier));
      if (file) return next(pathToFileURL(file).href, context);
    }
  }
  // next ships CommonJS subpath files ("next/cache" -> next/cache.js) without an exports map ESM can follow
  if (/^next\/[a-z-]+$/.test(specifier)) {
    try {
      return await next(specifier, context);
    } catch {
      return next(`${specifier}.js`, context);
    }
  }
  return next(specifier, context);
}
