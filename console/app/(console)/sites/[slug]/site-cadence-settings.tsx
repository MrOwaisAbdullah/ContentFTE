"use client";

// Site settings screen: the page owns the state and the single <form> so one save submits every group;
// the per-tab markup lives in ./site-settings-*-tab.tsx and the shared bits in ./site-settings-shared.tsx (CON-12).
import { useState, useTransition } from "react";
import { updateSiteSettingsAction, testSiteConnectionAction, type WpTestResult } from "@/actions/instances";
import { PendingButton } from "@/lib/interactive";
import type { SiteCadenceStatus, SiteInfo } from "@/lib/engine";
import { Info, Save, Settings, ShieldCheck } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { CadenceTelemetry, SettingsTabNav, type TabKey } from "./site-settings-shared";
import { CadenceTab } from "./site-settings-cadence-tab";
import { WordPressTab } from "./site-settings-wordpress-tab";
import { ImagesTab } from "./site-settings-images-tab";
import { ContentTab } from "./site-settings-content-tab";
import { SeoTab } from "./site-settings-seo-tab";

interface Props {
  site: SiteInfo;
  cadence?: SiteCadenceStatus | null;
}

export function SiteCadenceSettings({ site, cadence }: Props) {
  const settings = (site.settings || {}) as Record<string, any>;
  const wpSettings = (settings.wp || {}) as Record<string, any>;
  const imageSettings = (settings.image || {}) as Record<string, any>;
  const contentSettings = (settings.content || {}) as Record<string, any>;
  const budgetSettings = (settings.budget || {}) as Record<string, any>;
  const indexingSettings = (settings.indexing || {}) as Record<string, any>;
  const notifSettings = (settings.notifications || {}) as Record<string, any>;
  // Secret VALUES never reach the browser (stripped by lib/engine.ts); only
  // these booleans do. A blank secret input means "keep the stored one".
  const secretsSet = (site.secrets_set || {}) as Record<string, boolean>;
  const secretHint = (flag: string, empty: string) =>
    secretsSet[flag] ? "•••••••• saved — leave blank to keep" : empty;

  // Tab State
  const [activeTab, setActiveTab] = useState<TabKey>("cadence");

  // Cadence Form States
  const [frequency, setFrequency] = useState(String(settings.posting_frequency || cadence?.frequency || "every_2_days"));
  const [maxPosts, setMaxPosts] = useState(Number(settings.max_posts_per_cadence ?? cadence?.max_posts_per_cadence ?? 1));
  const [requireApproval, setRequireApproval] = useState(Boolean(settings.require_approval ?? cadence?.require_approval ?? true));
  const [autoPublish, setAutoPublish] = useState(Boolean(settings.auto_publish ?? cadence?.auto_publish ?? false));
  const [enforceCadence, setEnforceCadence] = useState(Boolean(settings.enforce_cadence ?? cadence?.enforced ?? false));
  const [publishMode, setPublishMode] = useState(String(settings.publish_mode || cadence?.publish_mode || site.publish_mode || "draft"));

  // WordPress Auth States
  const [wpBaseUrl, setWpBaseUrl] = useState(String(wpSettings.base_url || site.base_url || ""));
  const [wpUsername, setWpUsername] = useState(String(wpSettings.username || ""));
  const [wpPassword, setWpPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [testResult, setTestResult] = useState<WpTestResult | null>(null);
  const [isTestingWp, startTestingWp] = useTransition();

  // Image Pipeline States
  const [imagePreference, setImagePreference] = useState(String(imageSettings.image_preference || "stock_first"));
  const [stockThreshold, setStockThreshold] = useState(Number(imageSettings.stock_relevancy_threshold ?? 30));
  const [vlmModel, setVlmModel] = useState(String(imageSettings.vlm_model || "qwen/qwen3-vl-30b-a3b-instruct"));
  const [maxRevisions, setMaxRevisions] = useState(Number(imageSettings.max_revisions ?? 2));

  // Content & SEO States
  const [minWords, setMinWords] = useState(Number(contentSettings.min_words ?? 1500));
  const [brandVoice, setBrandVoice] = useState(String(contentSettings.brand_voice_prompt || ""));
  const [generateFaqs, setGenerateFaqs] = useState(Boolean(contentSettings.generate_faqs ?? true));
  const [monthlyBudget, setMonthlyBudget] = useState(String(budgetSettings.monthly_usd ?? ""));

  const [autoIndex, setAutoIndex] = useState(Boolean(indexingSettings.auto_index_on_publish ?? true));
  const [indexnowKey, setIndexnowKey] = useState("");
  const [bingKey, setBingKey] = useState("");
  const [gscProperty, setGscProperty] = useState(String(indexingSettings.search_console_property || settings.search_console_site_url || ""));

  // Webhooks
  const [discordWebhook, setDiscordWebhook] = useState("");
  const [notifyOnDraft, setNotifyOnDraft] = useState(Boolean(notifSettings.notify_on_draft ?? false));
  const [notifyOnApproval, setNotifyOnApproval] = useState(Boolean(notifSettings.notify_on_approval_needed ?? true));
  const [notifyOnPublish, setNotifyOnPublish] = useState(Boolean(notifSettings.notify_on_publish ?? true));

  const handleTestWp = () => {
    setTestResult(null);
    startTestingWp(async () => {
      const res = await testSiteConnectionAction(site.slug, {
        base_url: wpBaseUrl,
        username: wpUsername,
        app_password: wpPassword,
      });
      setTestResult(res);
    });
  };

  return (
    <div className="space-y-6">
      {/* Cadence Telemetry & Real-Time Status Card */}
      <CadenceTelemetry
        frequency={frequency}
        cadence={cadence}
        requireApproval={requireApproval}
        autoPublish={autoPublish}
      />

      {/* Main Settings Panel with Multi-Section Navigation */}
      <Card>
        <CardHeader className="pb-3 border-b border-line/50">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Settings className="h-4 w-4 text-accent" />
              <CardTitle className="text-sm font-semibold">Site Engine &amp; Feature Configuration</CardTitle>
            </div>
            <div className="flex items-center gap-1.5 text-xs text-ink-faint">
              <ShieldCheck className="h-4 w-4 text-emerald-500" />
              <span>Multi-Tenant Instance Control</span>
            </div>
          </div>
          <CardDescription className="text-xs">
            Manage cadence pacing, WordPress API credentials, AI image filters, brand voice guidelines, and SEO webhooks.
          </CardDescription>

          {/* Section Navigation Tabs */}
          <SettingsTabNav active={activeTab} onChange={setActiveTab} />
        </CardHeader>

        <CardContent className="pt-5">
          <form action={updateSiteSettingsAction} className="space-y-6" noValidate>
            <input type="hidden" name="slug" value={site.slug} />
            {/* Every tab stays mounted (hidden), so one save submits all groups; the action only touches the groups listed here. */}
            <input type="hidden" name="_groups" value="cadence wp image content budget indexing notifications" />

            <section
              hidden={activeTab !== "cadence"}
              id="site-settings-panel-cadence"
              role="tabpanel"
              aria-labelledby="site-settings-tab-cadence"
            >
              <CadenceTab
                frequency={frequency}
                setFrequency={setFrequency}
                maxPosts={maxPosts}
                setMaxPosts={setMaxPosts}
                publishMode={publishMode}
                setPublishMode={setPublishMode}
                requireApproval={requireApproval}
                setRequireApproval={setRequireApproval}
                autoPublish={autoPublish}
                setAutoPublish={setAutoPublish}
                enforceCadence={enforceCadence}
                setEnforceCadence={setEnforceCadence}
              />
            </section>

            <section
              hidden={activeTab !== "wordpress"}
              id="site-settings-panel-wordpress"
              role="tabpanel"
              aria-labelledby="site-settings-tab-wordpress"
            >
              <WordPressTab
                wpBaseUrl={wpBaseUrl}
                setWpBaseUrl={setWpBaseUrl}
                wpUsername={wpUsername}
                setWpUsername={setWpUsername}
                wpPassword={wpPassword}
                setWpPassword={setWpPassword}
                showPassword={showPassword}
                setShowPassword={setShowPassword}
                testResult={testResult}
                isTesting={isTestingWp}
                onTest={handleTestWp}
                secretHint={secretHint}
                secretsSet={secretsSet}
              />
            </section>

            <section
              hidden={activeTab !== "images"}
              id="site-settings-panel-images"
              role="tabpanel"
              aria-labelledby="site-settings-tab-images"
            >
              <ImagesTab
                imagePreference={imagePreference}
                setImagePreference={setImagePreference}
                stockThreshold={stockThreshold}
                setStockThreshold={setStockThreshold}
                maxRevisions={maxRevisions}
                setMaxRevisions={setMaxRevisions}
                vlmModel={vlmModel}
                setVlmModel={setVlmModel}
              />
            </section>

            <section
              hidden={activeTab !== "content"}
              id="site-settings-panel-content"
              role="tabpanel"
              aria-labelledby="site-settings-tab-content"
            >
              <ContentTab
                minWords={minWords}
                setMinWords={setMinWords}
                generateFaqs={generateFaqs}
                setGenerateFaqs={setGenerateFaqs}
                brandVoice={brandVoice}
                setBrandVoice={setBrandVoice}
                monthlyBudget={monthlyBudget}
                setMonthlyBudget={setMonthlyBudget}
              />
            </section>

            <section
              hidden={activeTab !== "seo"}
              id="site-settings-panel-seo"
              role="tabpanel"
              aria-labelledby="site-settings-tab-seo"
            >
              <SeoTab
                autoIndex={autoIndex}
                setAutoIndex={setAutoIndex}
                indexnowKey={indexnowKey}
                setIndexnowKey={setIndexnowKey}
                bingKey={bingKey}
                setBingKey={setBingKey}
                gscProperty={gscProperty}
                setGscProperty={setGscProperty}
                discordWebhook={discordWebhook}
                setDiscordWebhook={setDiscordWebhook}
                notifyOnDraft={notifyOnDraft}
                setNotifyOnDraft={setNotifyOnDraft}
                notifyOnApproval={notifyOnApproval}
                setNotifyOnApproval={setNotifyOnApproval}
                notifyOnPublish={notifyOnPublish}
                setNotifyOnPublish={setNotifyOnPublish}
                secretHint={secretHint}
                secretsSet={secretsSet}
              />
            </section>

            {/* Bottom Actions Row */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-4 border-t border-line/60">
              <div className="flex items-center gap-1.5 text-xs text-ink-faint">
                <Info className="h-3.5 w-3.5 text-ink-faint shrink-0" />
                <span>All changes persist into SQLite and apply across pipeline stages immediately.</span>
              </div>
              <PendingButton
                pendingLabel="Saving Settings…"
                className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-accent text-white font-mono text-xs font-semibold shadow-xs hover:brightness-110 transition-all cursor-pointer"
                leftIcon={<Save className="h-3.5 w-3.5" />}
              >
                Save Site Configuration
              </PendingButton>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
