// The picture service, connected without leaving the setup. It belongs to the engine, so every site uses it.
import { CircleCheck } from "lucide-react";
import { saveEngineSettingsAction } from "@/actions/instances";
import { HowTo, PicturesGuide } from "@/components/guides";
import type { SiteSetup } from "@/lib/engine";
import { PendingButton } from "@/lib/interactive";
import { BTN_PRIMARY } from "@/lib/ui";

const input =
  "touch-h w-full rounded-lg border border-line bg-card px-3 py-2 font-mono text-xs text-ink focus:border-accent focus:outline-none";

export function PictureService({ pictures, slug }: { pictures: SiteSetup["pictures"]; slug: string }) {
  if (!pictures) return null; // an engine from before this check
  if (pictures.ai) {
    return (
      <p className="flex items-center gap-2 rounded-xl border border-line bg-card px-4 py-3 text-sm text-ink">
        <CircleCheck className="h-4 w-4 shrink-0 text-emerald-500" aria-hidden />
        The picture service is connected.
      </p>
    );
  }
  const half = Boolean(pictures.account) !== Boolean(pictures.token);
  const saved = "Saved. Leave blank to keep it";
  return (
    <section aria-labelledby="picture-service" className="space-y-4 rounded-xl border border-accent/50 bg-card p-5 sm:p-6">
      <div>
        <h2 id="picture-service" className="text-base font-semibold text-ink">
          {half ? `Almost done: add the ${pictures.account ? "API token" : "account ID"}` : "First, connect the picture service"}
        </h2>
        <p className="mt-0.5 text-sm leading-6 text-ink-dim">
          {half
            ? `The ${pictures.account ? "account ID" : "API token"} is saved. Posts get no AI pictures until both are here.`
            : pictures.stock
            ? "Only stock photos work now. Connect Cloudflare to have pictures made for your posts."
            : "Until this is connected, posts get no photos or AI pictures."}{" "}
          You do this once for all your sites.
        </p>
      </div>
      <HowTo title="How to get these two values" open>
        <PicturesGuide />
      </HowTo>
      <form action={saveEngineSettingsAction} className="space-y-4">
        <input type="hidden" name="setup_slug" value={slug} />
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label htmlFor="CLOUDFLARE_ACCOUNT_ID" className="block text-xs font-semibold text-ink">Cloudflare account ID</label>
            <input id="CLOUDFLARE_ACCOUNT_ID" name="CLOUDFLARE_ACCOUNT_ID" type="text" autoComplete="off" required={!pictures.account} placeholder={pictures.account ? saved : undefined} className={input} />
          </div>
          <div className="space-y-1.5">
            <label htmlFor="CLOUDFLARE_API_TOKEN" className="block text-xs font-semibold text-ink">Cloudflare API token</label>
            <input id="CLOUDFLARE_API_TOKEN" name="CLOUDFLARE_API_TOKEN" type="password" autoComplete="off" required={!pictures.token} placeholder={pictures.token ? saved : undefined} className={input} />
          </div>
        </div>
        <div className="flex justify-end">
          <PendingButton pendingLabel="Saving…" className={`touch-h ${BTN_PRIMARY} justify-center`}>Connect pictures</PendingButton>
        </div>
      </form>
    </section>
  );
}
