"use client";

// Site settings screen: this component owns the state and the single <form> so one save submits every group;
// the per-tab markup lives in ./site-settings-*-tab.tsx and the shared bits in ./site-settings-shared.tsx (CON-12).
import { useEffect, useState, useTransition, type ReactNode } from "react";
import {
  updateSiteSettingsAction,
  testSiteAiAction,
  testSiteConnectionAction,
  type AiTestView,
  type WpTestResult,
} from "@/actions/instances";
import { PendingButton } from "@/lib/interactive";
import type { SiteCadenceStatus, SiteInfo, SiteSetup, SpendSummary } from "@/lib/engine";
import Link from "next/link";
import { ArrowRight, Info, Save } from "lucide-react";
import { BTN_GHOST, BTN_PRIMARY } from "@/lib/ui";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { automationOf, type AutomationLevel } from "@/lib/automation";
import { SettingsTabNav } from "./site-settings-shared";
import type { TabKey } from "./settings-tabs";
import type { StepKey } from "./setup-steps";
import { CadenceTab } from "./site-settings-cadence-tab";
import { WordPressTab } from "./site-settings-wordpress-tab";
import { OwnSiteTab } from "./site-settings-own-site-tab";
import { ImagesTab } from "./site-settings-images-tab";
import { ContentTab } from "./site-settings-content-tab";
import { SeoTab } from "./site-settings-seo-tab";
import { AiTab } from "./site-settings-ai-tab";

interface Props {
  site: SiteInfo;
  initialTab: TabKey;
  setup: SiteSetup | null;
  /** The API keys tab: its own forms, so it sits outside the settings form. */
  keysPanel: ReactNode;
  cadence?: SiteCadenceStatus | null;
  /** Month-to-date spend and plan usage from the engine, shown next to the limits. */
  spend?: SpendSummary | null;
  /** The engines created on the Engine settings page, for assigning this site to one. */
  engines?: { slug: string; name: string; kind: string }[];
  /** Guided setup: show and save only the tab of this step, then open the next step. */
  wizard?: { step: StepKey; next: StepKey; backHref?: string; skipHref: string; optional: boolean };
}

/** What each step saves. The other groups are not on the form, so they keep their stored values. */
const WIZARD_GROUPS: Partial<Record<TabKey, string>> = {
  wordpress: "wp",
  ai: "engine ai",
  content: "content",
  images: "image",
  cadence: "cadence",
};

export function SiteCadenceSettings({
  site,
  initialTab,
  setup,
  keysPanel,
  cadence,
  spend,
  engines = [],
  wizard,
}: Props) {
  const wordpress = site.site_type === "wordpress";
  const settings = (site.settings || {}) as Record<string, any>;
  const wpSettings = (settings.wp || {}) as Record<string, any>;
  const imageSettings = (settings.image || {}) as Record<string, any>;
  const contentSettings = (settings.content || {}) as Record<string, any>;
  const budgetSettings = (settings.budget || {}) as Record<string, any>;
  const aiSettings = (settings.ai || {}) as Record<string, any>;
  const limitSettings = (settings.limits || {}) as Record<string, any>;
  const indexingSettings = (settings.indexing || {}) as Record<string, any>;
  const notifSettings = (settings.notifications || {}) as Record<string, any>;
  // Secret VALUES never reach the browser (stripped by lib/engine.ts); only
  // these booleans do. A blank secret input means "keep the stored one".
  const secretsSet = (site.secrets_set || {}) as Record<string, boolean>;
  const secretHint = (flag: string, empty: string) =>
    secretsSet[flag] ? "•••••••• saved. Leave blank to keep" : empty;

  // Tab State
  const [activeTab, setActiveTab] = useState<TabKey>(initialTab);
  useEffect(() => setActiveTab(initialTab), [initialTab]);
  const changeTab = (tab: TabKey) => {
    setActiveTab(tab);
    // Every tab stays mounted, so only the address changes and nothing typed is lost.
    const url = new URL(window.location.href);
    url.searchParams.set("tab", tab);
    window.history.replaceState(null, "", url);
  };

  // Cadence Form States
  // "manual" used to be a frequency; it is now the "Off" automation level, so the schedule picker starts on the default.
  const storedFrequency = String(settings.posting_frequency || cadence?.frequency || "every_2_days");
  const [frequency, setFrequency] = useState(storedFrequency === "manual" ? "every_2_days" : storedFrequency);
  const [maxPosts, setMaxPosts] = useState(Number(settings.max_posts_per_cadence ?? cadence?.max_posts_per_cadence ?? 1));
  const [automation, setAutomation] = useState<AutomationLevel>(automationOf(settings));
  const [enforceCadence, setEnforceCadence] = useState(Boolean(settings.enforce_cadence ?? cadence?.enforced ?? false));
  const [publishMode, setPublishMode] = useState(String(settings.publish_mode || cadence?.publish_mode || site.publish_mode || "draft"));

  const [personApproves, setPersonApproves] = useState(
    ((settings.content_rules || {}) as Record<string, any>).person_approves !== false,
  );
  const [siteAddress, setSiteAddress] = useState(String(site.base_url || ""));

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
  const [allowedDomains, setAllowedDomains] = useState(
    (((settings.content_rules || {}) as Record<string, any>).allowed_domains || []).join("\n"),
  );
  const [generateFaqs, setGenerateFaqs] = useState(Boolean(contentSettings.generate_faqs ?? true));
  // Limits and AI connection. Blank = the engine's default; 0 = no limit.
  const [monthlyBudget, setMonthlyBudget] = useState(String(budgetSettings.monthly_usd ?? ""));
  const [articlesPerMonth, setArticlesPerMonth] = useState(String(limitSettings.articles_per_month ?? ""));
  const [requestsPerMinute, setRequestsPerMinute] = useState(String(limitSettings.requests_per_minute ?? ""));
  const [engineSlug, setEngineSlug] = useState(String(((settings.engine || {}) as Record<string, any>).slug || ""));
  const savedAiMode = aiSettings.gemini_base_url || secretsSet.ai_gemini_api_key ? "own" : "pooled";
  const [aiMode, setAiMode] = useState<"pooled" | "own">(savedAiMode);
  const [routerUrl, setRouterUrl] = useState(String(aiSettings.gemini_base_url || ""));
  const [routerToken, setRouterToken] = useState("");
  const [geminiKey, setGeminiKey] = useState("");
  const [aiResult, setAiResult] = useState<AiTestView | null>(null);
  const [isTestingAi, startTestingAi] = useTransition();
  // A typed key only gets saved when the site uses its own connection, so typing one switches to that.
  const changeGeminiKey = (value: string) => {
    setGeminiKey(value);
    setAiMode(value.trim() ? "own" : savedAiMode);
  };
  const handleTestAi = () => {
    setAiResult(null);
    startTestingAi(async () => setAiResult(await testSiteAiAction(site.slug, geminiKey)));
  };

  const [autoIndex, setAutoIndex] = useState(Boolean(indexingSettings.auto_index_on_publish ?? true));
  const [indexnowKey, setIndexnowKey] = useState("");
  const [bingKey, setBingKey] = useState("");
  const [gscProperty, setGscProperty] = useState(String(indexingSettings.search_console_property || settings.search_console_site_url || ""));

  // Webhooks
  const [discordWebhook, setDiscordWebhook] = useState("");
  const [notifyOnDraft, setNotifyOnDraft] = useState(Boolean(notifSettings.notify_on_draft ?? false));
  const [notifyOnApproval, setNotifyOnApproval] = useState(Boolean(notifSettings.notify_on_approval_needed ?? true));
  const [notifyOnPublish, setNotifyOnPublish] = useState(Boolean(notifSettings.notify_on_publish ?? true));

  const shows = (tab: TabKey) => !wizard || tab === initialTab;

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
    <Card>
      {wizard ? null : (
        <CardHeader className="border-b border-line/50 pb-3">
          <SettingsTabNav active={activeTab} onChange={changeTab} wordpress={wordpress} />
        </CardHeader>
      )}

      <CardContent className="pt-5">
          <form action={updateSiteSettingsAction} className="space-y-6" noValidate hidden={activeTab === "keys"}>
            <input type="hidden" name="slug" value={site.slug} />
            <input type="hidden" name="tab" value={activeTab} />
            {/* Every tab stays mounted (hidden), so one save submits all groups; the action only touches the groups listed here. */}
            <input
              type="hidden"
              name="_groups"
              value={
                wizard
                  ? initialTab === "wordpress" && !wordpress
                    ? "delivery"
                    : (WIZARD_GROUPS[initialTab] ?? "")
                  : `cadence ${wordpress ? "wp" : "delivery"} engine ai limits budget image content indexing notifications`
              }
            />
            {wizard ? (
              <>
                <input type="hidden" name="setup_step" value={wizard.step} />
                <input type="hidden" name="setup_next" value={wizard.next} />
              </>
            ) : null}

            {shows("cadence") ? (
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
                automation={automation}
                setAutomation={setAutomation}
                personApproves={personApproves}
                setPersonApproves={setPersonApproves}
                rulesOff={setup !== null && !setup.person_approves}
                enforceCadence={enforceCadence}
                setEnforceCadence={setEnforceCadence}
              />
            </section>
            ) : null}

            {shows("wordpress") ? (
            <section
              hidden={activeTab !== "wordpress"}
              id="site-settings-panel-wordpress"
              role="tabpanel"
              aria-labelledby="site-settings-tab-wordpress"
            >
              {wordpress ? (
                <WordPressTab
                  siteAddress={siteAddress}
                  setSiteAddress={setSiteAddress}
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
              ) : (
                <OwnSiteTab
                  slug={site.slug}
                  siteAddress={siteAddress}
                  setSiteAddress={setSiteAddress}
                  secretHint={secretHint}
                  secretsSet={secretsSet}
                />
              )}
            </section>
            ) : null}

            {shows("images") ? (
            <section
              hidden={activeTab !== "images"}
              id="site-settings-panel-images"
              role="tabpanel"
              aria-labelledby="site-settings-tab-images"
            >
              <ImagesTab
                slug={site.slug}
                imagePreference={imagePreference}
                setImagePreference={setImagePreference}
                stockThreshold={stockThreshold}
                setStockThreshold={setStockThreshold}
                maxRevisions={maxRevisions}
                setMaxRevisions={setMaxRevisions}
                vlmModel={vlmModel}
                setVlmModel={setVlmModel}
                pictures={wizard ? undefined : setup?.pictures}
                look={imageSettings}
              />
            </section>
            ) : null}

            {shows("content") ? (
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
                allowedDomains={allowedDomains}
                setAllowedDomains={setAllowedDomains}
                settings={settings}
              />
            </section>
            ) : null}

            {shows("ai") ? (
            <section
              hidden={activeTab !== "ai"}
              id="site-settings-panel-ai"
              role="tabpanel"
              aria-labelledby="site-settings-tab-ai"
            >
              <AiTab
                engines={engines}
                engineSlug={engineSlug}
                setEngineSlug={setEngineSlug}
                aiMode={aiMode}
                setAiMode={setAiMode}
                routerUrl={routerUrl}
                setRouterUrl={setRouterUrl}
                routerToken={routerToken}
                setRouterToken={setRouterToken}
                geminiKey={geminiKey}
                setGeminiKey={changeGeminiKey}
                ai={setup?.ai ?? null}
                testResult={aiResult}
                isTesting={isTestingAi}
                onTest={handleTestAi}
                simple={Boolean(wizard)}
                monthlyBudget={monthlyBudget}
                setMonthlyBudget={setMonthlyBudget}
                articlesPerMonth={articlesPerMonth}
                setArticlesPerMonth={setArticlesPerMonth}
                requestsPerMinute={requestsPerMinute}
                setRequestsPerMinute={setRequestsPerMinute}
                secretHint={secretHint}
                secretsSet={secretsSet}
                usage={spend?.usage ?? null}
                budget={spend?.budget ?? null}
              />
            </section>
            ) : null}

            {shows("seo") ? (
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
            ) : null}

            {wizard ? (
              <div className="flex flex-col-reverse gap-3 border-t border-line/60 pt-5 sm:flex-row sm:items-center sm:justify-between">
                {wizard.backHref ? (
                  <Link href={wizard.backHref} className={`touch-h ${BTN_GHOST} justify-center`}>Back</Link>
                ) : (
                  <span />
                )}
                <div className="flex flex-col-reverse gap-3 sm:flex-row sm:items-center">
                  <Link href={wizard.skipHref} className="touch-h inline-flex items-center justify-center px-2 text-sm text-ink-dim hover:text-ink hover:underline">
                    {wizard.optional ? "Skip" : "Do this later"}
                  </Link>
                  <PendingButton pendingLabel="Saving…" className={`touch-h ${BTN_PRIMARY} justify-center px-5 py-2.5 text-sm`}>
                    Save and continue
                    <ArrowRight className="h-4 w-4" aria-hidden />
                  </PendingButton>
                </div>
              </div>
            ) : (
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-4 border-t border-line/60">
              <div className="flex items-center gap-1.5 text-xs text-ink-faint">
                <Info className="h-3.5 w-3.5 text-ink-faint shrink-0" />
                <span>Changes apply to the next article.</span>
              </div>
              <PendingButton
                pendingLabel="Saving…"
                className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-accent text-white font-mono text-xs font-semibold shadow-xs hover:brightness-110 transition-all cursor-pointer"
                leftIcon={<Save className="h-3.5 w-3.5" />}
              >
                Save settings
              </PendingButton>
            </div>
            )}
          </form>

          {wizard ? null : (
          <section
            hidden={activeTab !== "keys"}
            id="site-settings-panel-keys"
            role="tabpanel"
            aria-labelledby="site-settings-tab-keys"
          >
            {keysPanel}
          </section>
          )}
      </CardContent>
    </Card>
  );
}
