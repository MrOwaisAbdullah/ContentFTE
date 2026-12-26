"use server";
/* After publishing: run the check, add the chosen links, save the author. Each ends on the page with a message. */
import { revalidatePath } from "next/cache";
import { redirect } from "@/lib/flash-redirect";
import { requireOperator } from "@/lib/guard";
import { engine, clearEngineCache } from "@/lib/engine";
import { cleanText, parseSlug } from "@/lib/action-input.ts";

const PAGE = "/after-publishing";

async function finish(site: string, send: () => Promise<string>) {
  let ok = "";
  let err = "";
  try {
    ok = await send();
  } catch (e) {
    err = (e instanceof Error ? e.message : "The engine did not answer.").replace(/^\d{3}\s*/, "");
  }
  clearEngineCache();
  revalidatePath(PAGE);
  redirect(`${PAGE}?${new URLSearchParams({ site, ...(err ? { err } : { ok }) })}`);
}

function siteOf(formData: FormData): string {
  return parseSlug(String(formData.get("site") || "")) || redirect(`${PAGE}?err=${encodeURIComponent("choose a site first")}`);
}

export async function checkPublishedAction(formData: FormData) {
  await requireOperator(formData, PAGE, "reviewer");
  const site = siteOf(formData);
  await finish(site, async () => {
    const res = await engine<{ checked: number; missing: number }>(`/sites/${site}/after-publishing/check`, { method: "POST", json: {}, timeoutMs: 240_000 });
    return `Checked ${res.checked} published ${res.checked === 1 ? "page" : "pages"}. ${res.missing} missing.`;
  });
}

// Owner only: it changes pages that are already live.
export async function addLinksAction(formData: FormData) {
  await requireOperator(formData, PAGE, "owner");
  const site = siteOf(formData);
  // One "source:target" per tick, or the single button that was pressed.
  const links = formData
    .getAll("link")
    .map((v) => String(v).match(/^(\d{1,9}):(\d{1,9})$/))
    .filter((m): m is RegExpMatchArray => !!m)
    .map((m) => ({ source_id: Number(m[1]), target_id: Number(m[2]) }));
  await finish(site, async () => {
    if (!links.length) throw new Error("Tick at least one link first.");
    const res = await engine<{ added: number; results: { ok: boolean; problem?: string; note?: string }[] }>(
      `/sites/${site}/after-publishing/links`,
      { method: "POST", json: { links }, timeoutMs: 240_000 },
    );
    const trouble = res.results.map((r) => r.problem || r.note).filter(Boolean);
    return `${res.added} ${res.added === 1 ? "link" : "links"} added.${trouble.length ? ` ${[...new Set(trouble)].join(". ")}.` : ""}`;
  });
}

export async function saveAuthorAction(formData: FormData) {
  await requireOperator(formData, PAGE, "owner");
  const site = siteOf(formData);
  const json = {
    name: cleanText(String(formData.get("name") || ""), 120),
    url: cleanText(String(formData.get("url") || ""), 300),
    job_title: cleanText(String(formData.get("job_title") || ""), 120),
  };
  await finish(site, async () => {
    await engine(`/sites/${site}/author`, { method: "PUT", json });
    return "Author saved. New and updated posts carry it.";
  });
}
