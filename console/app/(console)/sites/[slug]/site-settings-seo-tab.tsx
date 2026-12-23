"use client";

// SEO indexing and notification webhooks tab of the site settings screen (CON-12).
import { DiscordGuide, HowTo } from "@/components/guides";
import { Bell, Zap } from "lucide-react";
import { ClearSecret, type SecretsSet } from "./site-settings-shared";

export interface SeoTabProps {
  autoIndex: boolean;
  setAutoIndex: (v: boolean) => void;
  indexnowKey: string;
  setIndexnowKey: (v: string) => void;
  bingKey: string;
  setBingKey: (v: string) => void;
  gscProperty: string;
  setGscProperty: (v: string) => void;
  discordWebhook: string;
  setDiscordWebhook: (v: string) => void;
  notifyOnDraft: boolean;
  setNotifyOnDraft: (v: boolean) => void;
  notifyOnApproval: boolean;
  setNotifyOnApproval: (v: boolean) => void;
  notifyOnPublish: boolean;
  setNotifyOnPublish: (v: boolean) => void;
  secretHint: (flag: string, empty: string) => string;
  secretsSet: SecretsSet;
}

export function SeoTab({
  autoIndex,
  setAutoIndex,
  indexnowKey,
  setIndexnowKey,
  bingKey,
  setBingKey,
  gscProperty,
  setGscProperty,
  discordWebhook,
  setDiscordWebhook,
  notifyOnDraft,
  setNotifyOnDraft,
  notifyOnApproval,
  setNotifyOnApproval,
  notifyOnPublish,
  setNotifyOnPublish,
  secretHint,
  secretsSet,
}: SeoTabProps) {
  return (
    <div className="space-y-6 animate-fadeIn">
      <div className="rounded-xl border border-line bg-surface/20 p-4 space-y-4">
        <div className="flex items-center justify-between pb-2 border-b border-line/60">
          <div className="flex items-center gap-2">
            <Zap className="h-4 w-4 text-accent" />
            <h4 className="text-xs font-semibold uppercase tracking-wider text-ink">
              Tell search engines about new posts
            </h4>
          </div>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              name="auto_index_on_publish"
              value="1"
              checked={autoIndex}
              onChange={(e) => setAutoIndex(e.target.checked)}
              className="h-4 w-4 accent-accent rounded"
            />
            <span className="text-xs font-medium text-ink">Send each published post</span>
          </label>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="space-y-1.5">
            <label htmlFor="site-cadence-settings-indexnow-key" className="block text-xs font-medium text-ink-dim">
              IndexNow API Key
            </label>
            <input
              id="site-cadence-settings-indexnow-key"
              type="text"
              name="indexnow_key"
              value={indexnowKey}
              onChange={(e) => setIndexnowKey(e.target.value)}
              placeholder={secretHint("indexnow_key", "")}
              autoComplete="off"
              className="w-full px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
            />
            <p className="text-[10px] text-ink-faint">
              Optional. Lets Bing and other search engines know about a post right away.
            </p>
            <ClearSecret flag="indexnow_key" label="IndexNow key" saved={Boolean(secretsSet.indexnow_key)} />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="site-cadence-settings-bing-wmt-key" className="block text-xs font-medium text-ink-dim">
              Bing Webmaster Tools API Key
            </label>
            <input
              id="site-cadence-settings-bing-wmt-key"
              type="text"
              name="bing_wmt_key"
              value={bingKey}
              onChange={(e) => setBingKey(e.target.value)}
              placeholder={secretHint("bing_wmt_key", "")}
              autoComplete="off"
              className="w-full px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
            />
            <ClearSecret flag="bing_wmt_key" label="Bing key" saved={Boolean(secretsSet.bing_wmt_key)} />
          </div>

          <div className="space-y-1.5 md:col-span-2">
            <label
              htmlFor="site-cadence-settings-search-console-property"
              className="block text-xs font-medium text-ink-dim"
            >
              Google Search Console property address
            </label>
            <input
              id="site-cadence-settings-search-console-property"
              type="text"
              name="search_console_property"
              value={gscProperty}
              onChange={(e) => setGscProperty(e.target.value)}
              placeholder="Copy it from Search Console"
              className="w-full px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
            />
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-line bg-surface/20 p-4 space-y-4">
        <div className="flex items-center gap-2 pb-2 border-b border-line/60">
          <Bell className="h-4 w-4 text-accent" />
          <h4 className="text-xs font-semibold uppercase tracking-wider text-ink">
            Alerts in Discord
          </h4>
        </div>
        <HowTo title="How to get the Discord address">
          <DiscordGuide />
        </HowTo>

        <div className="space-y-1.5">
          <label htmlFor="site-cadence-settings-discord-webhook-url" className="block text-xs font-medium text-ink-dim">
            Discord webhook URL
          </label>
          <input
            id="site-cadence-settings-discord-webhook-url"
            type="url"
            name="discord_webhook_url"
            value={discordWebhook}
            onChange={(e) => setDiscordWebhook(e.target.value)}
            placeholder={secretHint("discord_webhook_url", "")}
            autoComplete="off"
            className="w-full px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
          />
          <ClearSecret
            flag="discord_webhook_url"
            label="webhook URL"
            saved={Boolean(secretsSet.discord_webhook_url)}
          />
        </div>

        <fieldset className="space-y-2 pt-1">
          <legend className="block text-xs font-medium text-ink-dim">Send an alert when</legend>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <label className="flex items-center gap-2 text-xs text-ink cursor-pointer">
              <input
                type="checkbox"
                name="notify_on_draft"
                value="1"
                checked={notifyOnDraft}
                onChange={(e) => setNotifyOnDraft(e.target.checked)}
                className="h-3.5 w-3.5 accent-accent rounded"
              />
              <span>A draft is written</span>
            </label>

            <label className="flex items-center gap-2 text-xs text-ink cursor-pointer">
              <input
                type="checkbox"
                name="notify_on_approval_needed"
                value="1"
                checked={notifyOnApproval}
                onChange={(e) => setNotifyOnApproval(e.target.checked)}
                className="h-3.5 w-3.5 accent-accent rounded"
              />
              <span>A post needs approval</span>
            </label>

            <label className="flex items-center gap-2 text-xs text-ink cursor-pointer">
              <input
                type="checkbox"
                name="notify_on_publish"
                value="1"
                checked={notifyOnPublish}
                onChange={(e) => setNotifyOnPublish(e.target.checked)}
                className="h-3.5 w-3.5 accent-accent rounded"
              />
              <span>A post is published</span>
            </label>
          </div>
        </fieldset>
      </div>
    </div>
  );
}
