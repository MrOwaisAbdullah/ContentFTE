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

export const plainPictureProblem = (reason: string): string => {
  const text = reason.replace(/^featured: /, "Featured picture: ").replace(/^inpost\[([^\]]*)\]: /, 'Picture for "$1": ');
  if (needsPictureService(text)) {
    return (
      "no picture service is connected. Add a Cloudflare account ID and API token under AI & engine, " +
      "or choose Plain gradient in the site's Images settings"
    );
  }
  if (/stock_only/.test(text)) return "the site allows stock photos only. Change this in the site's Images settings";
  return text;
};

export function stageImagesMessage(result: StageImagesResult | null | undefined): { ok?: string; err?: string } {
  const made = (result?.featured ? 1 : 0) + (result?.inpost ?? 0);
  const problems = (result?.errors ?? []).map(plainPictureProblem);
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
