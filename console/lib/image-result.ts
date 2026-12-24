// What to tell the operator after "Make the pictures": the engine answers 200 even when it made none.

export interface StageImagesResult {
  images?: number;
  featured?: boolean;
  inpost?: number;
  skipped?: string;
  errors?: string[];
}

/** No Cloudflare and no stock photo key: only the setup step can fix this, trying again cannot. */
export const needsPictureService = (reason: string): boolean => /no image provider credentials/i.test(reason);

export interface PictureServices {
  ai: boolean;
  stock: boolean;
  /** Which half of the Cloudflare connection is saved. Missing on an older engine. */
  account?: boolean;
  token?: boolean;
}

/** Can pictures be made now, and if not, what is missing in words. Unknown (an older engine) counts as ready. */
export function pictureConnection(p: PictureServices | undefined): { ready: boolean; why: string; button: string } {
  if (!p || p.ai || p.stock) return { ready: true, why: "", button: "" };
  if (p.account && !p.token) {
    return { ready: false, why: "the Cloudflare account ID is saved, but the API token is missing", button: "Add the API token" };
  }
  if (p.token && !p.account) {
    return { ready: false, why: "the Cloudflare API token is saved, but the account ID is missing", button: "Add the account ID" };
  }
  return { ready: false, why: "no picture service is connected yet", button: "Connect a picture service" };
}

/** The saved Cloudflare values are wrong: every picture fails the same way until they are entered again. */
export const pictureKeyRefused = (reason: string): boolean => /cloudflare refused/i.test(reason);

export const plainPictureProblem = (reason: string): string => {
  if (pictureKeyRefused(reason)) return "Cloudflare refused the saved API token or account ID. Enter both again on the AI & engine page";
  if (/cloudflare limit is used up/i.test(reason)) return "the Cloudflare limit is used up for now. Try again later";
  const text = reason.replace(/^featured: /, "Featured picture: ").replace(/^inpost\[([^\]]*)\]: /, 'Picture for "$1": ');
  if (needsPictureService(text)) {
    if (/API_TOKEN is missing/.test(text)) return "the Cloudflare account ID is saved, but the API token is missing. Add it in the site's setup, under Pictures";
    if (/ACCOUNT_ID is missing/.test(text)) return "the Cloudflare API token is saved, but the account ID is missing. Add it in the site's setup, under Pictures";
    return (
      "no picture service is connected. Add a Cloudflare account ID and API token under AI & engine, " +
      "or choose Plain gradient in the site's Images settings"
    );
  }
  if (/stock_only/.test(text)) return "the site allows stock photos only. Change this in the site's Images settings";
  // Several pictures that failed for no stated reason: one sentence, not the engine's list.
  if (/; inpost\[/.test(text)) return "the picture service gave no picture that fits";
  return text
    .replace(/All image generation services failed/, "the picture service gave no picture that fits")
    .replace(/No in-post image available: .*/, "no picture that fits was found");
};

export function stageImagesMessage(result: StageImagesResult | null | undefined): { ok?: string; err?: string } {
  const made = (result?.featured ? 1 : 0) + (result?.inpost ?? 0);
  const problems = [...new Set((result?.errors ?? []).map(plainPictureProblem))];
  if (made > 0) {
    const ready = `${made} ${made === 1 ? "picture is" : "pictures are"} ready.`;
    return { ok: problems.length ? `${ready} Not made: ${problems.join("; ").slice(0, 300)}` : ready };
  }
  if ((result?.images ?? 0) > 0) {
    return { ok: "This article already has its pictures. To change one, use Make this picture again." };
  }
  const why = result?.skipped ? plainPictureProblem(result.skipped) : problems.join("; ").slice(0, 400);
  return { err: `No pictures were made: ${why || "the picture service returned nothing"}.` };
}
