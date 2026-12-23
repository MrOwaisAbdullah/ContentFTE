"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "@/lib/flash-redirect";
import { engine, clearEngineCache, EngineError } from "@/lib/engine";
import { requireOperator } from "@/lib/guard";
import { stageLanding } from "@/lib/article-steps";

/** Start one pipeline step in the background, then return to the page that shows its result. */
export async function runStageAction(formData: FormData) {
  await requireOperator(formData);
  const stage = String(formData.get("stage") || "");
  const from = String(formData.get("from") || "");
  const site = String(formData.get("site") || formData.get("site_slug") || "").trim();
  try {
    await engine(`/run/${encodeURIComponent(stage)}`, {
      method: "POST",
      json: site ? { site_slug: site } : {},
    });
  } catch (e) {
    const msg = e instanceof EngineError ? e.message : String(e);
    redirect(stageLanding(stage, from, site, msg));
  }
  clearEngineCache();
  revalidatePath("/");
  redirect(stageLanding(stage, from, site));
}
