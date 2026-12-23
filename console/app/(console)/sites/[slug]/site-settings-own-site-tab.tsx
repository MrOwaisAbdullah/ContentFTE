"use client";

// Connection of a site that is not WordPress: where its posts are sent, and the secret both sides share.
import { useState, useTransition } from "react";
import { AlertCircle, CheckCircle2, RefreshCw } from "lucide-react";
import { testSiteDeliveryAction, type DeliveryTestResult } from "@/actions/instances";
import { CopyText } from "@/components/copy-text";
import { HowTo, OwnSiteGuide } from "@/components/guides";
import { BTN_GHOST } from "@/lib/ui";
import { ClearSecret, type SecretsSet } from "./site-settings-shared";

const input =
  "w-full rounded-lg border border-line bg-card px-3 py-2 font-mono text-xs text-ink focus:border-accent focus:outline-none";

export function OwnSiteTab({
  slug,
  siteAddress,
  setSiteAddress,
  secretHint,
  secretsSet,
}: {
  slug: string;
  siteAddress: string;
  setSiteAddress: (v: string) => void;
  secretHint: (flag: string, empty: string) => string;
  secretsSet: SecretsSet;
}) {
  const [address, setAddress] = useState("");
  const [secret, setSecret] = useState("");
  const [result, setResult] = useState<DeliveryTestResult | null>(null);
  const [testing, startTest] = useTransition();
  const saved = Boolean(secretsSet.delivery_webhook_url);

  const makeSecret = () =>
    setSecret(Array.from(crypto.getRandomValues(new Uint8Array(32)), (b) => b.toString(16).padStart(2, "0")).join(""));
  const test = () => {
    setResult(null);
    startTest(async () => setResult(await testSiteDeliveryAction(slug, address, secret)));
  };

  return (
    <div className="space-y-6 animate-fadeIn">
      <HowTo title="How to connect your website" open={!saved}>
        <OwnSiteGuide />
      </HowTo>

      <div className="space-y-1.5">
        <label htmlFor="site_address" className="block text-xs font-semibold text-ink">Site address</label>
        <input
          id="site_address"
          name="base_url"
          type="url"
          value={siteAddress}
          onChange={(e) => setSiteAddress(e.target.value)}
          className={input}
        />
        <p className="text-xs text-ink-faint">The full web address of your site, starting with https.</p>
      </div>

      <div className="space-y-1.5">
        <label htmlFor="delivery_webhook_url" className="block text-xs font-semibold text-ink">
          Address that receives posts
        </label>
        <input
          id="delivery_webhook_url"
          name="delivery_webhook_url"
          type="url"
          autoComplete="off"
          value={address}
          onChange={(e) => setAddress(e.target.value)}
          placeholder={secretHint("delivery_webhook_url", "https://your-site.com/api/contentfte")}
          className={input}
        />
        <p className="text-xs text-ink-faint">Each published post is sent here.</p>
        <ClearSecret flag="delivery_webhook_url" label="address" saved={saved} />
      </div>

      <div className="space-y-1.5">
        <label htmlFor="delivery_secret" className="block text-xs font-semibold text-ink">Shared secret</label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id="delivery_secret"
            name="delivery_secret"
            type="text"
            autoComplete="off"
            spellCheck={false}
            value={secret}
            onChange={(e) => setSecret(e.target.value)}
            placeholder={secretHint("delivery_secret", "")}
            className={input}
          />
          <div className="flex shrink-0 gap-2">
            <button type="button" onClick={makeSecret} className={`touch-h ${BTN_GHOST}`}>Make a secret</button>
            {secret ? <CopyText text={secret} /> : null}
          </div>
        </div>
        <p className="text-xs text-ink-faint">
          Save the same secret on your website, so it can tell that a post really came from here. It is not shown again after you save.
        </p>
        <ClearSecret flag="delivery_secret" label="secret" saved={Boolean(secretsSet.delivery_secret)} />
      </div>

      <div className="flex flex-col gap-3 border-t border-line/60 pt-4 sm:flex-row sm:items-center">
        <button type="button" onClick={test} disabled={testing} className={`touch-h ${BTN_GHOST} justify-center`}>
          <RefreshCw className={`h-3.5 w-3.5 ${testing ? "animate-spin" : ""}`} aria-hidden />
          {testing ? "Sending…" : "Send a test message"}
        </button>
        <div role="status" aria-live="polite" className="min-w-0 flex-1">
          {result ? (
            <p className="flex items-start gap-2 text-sm text-ink">
              {result.ok ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" aria-hidden />
              ) : (
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-500" aria-hidden />
              )}
              <span className="min-w-0 break-words">{result.ok ? result.message : result.error}</span>
            </p>
          ) : null}
        </div>
      </div>
    </div>
  );
}
