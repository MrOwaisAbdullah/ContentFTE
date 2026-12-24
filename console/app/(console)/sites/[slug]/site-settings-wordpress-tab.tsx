"use client";

// WordPress credentials and connection probe tab of the site settings screen (CON-12).
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  Globe,
  RefreshCw,
} from "lucide-react";
import type { WpTestResult } from "@/actions/instances";
import { HowTo, WordPressGuide } from "@/components/guides";
import { ClearSecret, type SecretsSet } from "./site-settings-shared";

export interface WordPressTabProps {
  siteAddress: string;
  setSiteAddress: (v: string) => void;
  wpBaseUrl: string;
  setWpBaseUrl: (v: string) => void;
  wpUsername: string;
  setWpUsername: (v: string) => void;
  wpPassword: string;
  setWpPassword: (v: string) => void;
  showPassword: boolean;
  setShowPassword: (v: boolean) => void;
  testResult: WpTestResult | null;
  isTesting: boolean;
  onTest: () => void;
  secretHint: (flag: string, empty: string) => string;
  secretsSet: SecretsSet;
}

export function WordPressTab({
  siteAddress,
  setSiteAddress,
  wpBaseUrl,
  setWpBaseUrl,
  wpUsername,
  setWpUsername,
  wpPassword,
  setWpPassword,
  showPassword,
  setShowPassword,
  testResult,
  isTesting,
  onTest,
  secretHint,
  secretsSet,
}: WordPressTabProps) {
  return (
    <div className="space-y-6 animate-fadeIn">
      <HowTo title="How to get a WordPress application password" open={!secretsSet.wp_app_password}>
        <WordPressGuide siteUrl={wpBaseUrl} />
      </HowTo>
      <div className="rounded-xl border border-line bg-surface/20 p-4 space-y-4">
        <div className="flex items-center gap-2 pb-2 border-b border-line/60">
          <Globe className="h-4 w-4 text-accent" aria-hidden />
          <h2 className="text-xs font-semibold uppercase tracking-wider text-ink">Connect WordPress</h2>
        </div>

        <p className="text-xs text-ink-faint">
          Fill in the address, username and application password, then save. You can test the connection first.
        </p>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
          <div className="space-y-1.5">
            <label htmlFor="site-cadence-settings-wp-base-url" className="block text-xs font-medium text-ink-dim">
              WordPress site address
            </label>
            <input
              id="site-cadence-settings-wp-base-url"
              type="url"
              name="wp_base_url"
              value={wpBaseUrl}
              onChange={(e) => setWpBaseUrl(e.target.value)}
                            className="w-full px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="site-cadence-settings-wp-username" className="block text-xs font-medium text-ink-dim">
              WordPress username
            </label>
            <input
              id="site-cadence-settings-wp-username"
              type="text"
              name="wp_username"
              value={wpUsername}
              onChange={(e) => setWpUsername(e.target.value)}
                            className="w-full px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
            />
          </div>

          <div className="space-y-1.5 md:col-span-2">
            <div className="flex items-center justify-between">
              <label htmlFor="site-cadence-settings-wp-app-password" className="block text-xs font-medium text-ink-dim">
                WordPress application password
              </label>
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="inline-flex items-center gap-1 text-[11px] text-accent hover:underline cursor-pointer"
              >
                {showPassword ? <EyeOff className="h-3 w-3" /> : <Eye className="h-3 w-3" />}
                <span>{showPassword ? "Hide" : "Show"} password</span>
              </button>
            </div>
            <input
              id="site-cadence-settings-wp-app-password"
              type={showPassword ? "text" : "password"}
              name="wp_app_password"
              value={wpPassword}
              onChange={(e) => setWpPassword(e.target.value)}
              placeholder={secretHint("wp_app_password", "")}
              autoComplete="new-password"
              className="w-full px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
            />
            <p className="text-[11px] text-ink-faint">
              This is not your login password. The guide above shows how to create one.
            </p>
            <ClearSecret
              flag="wp_app_password"
              label="application password"
              saved={Boolean(secretsSet.wp_app_password)}
            />
          </div>
        </div>

        <div className="space-y-1.5 border-t border-line/60 pt-4">
          <label htmlFor="site_address" className="block text-xs font-medium text-ink-dim">Address your visitors use</label>
          <input
            id="site_address"
            type="url"
            name="base_url"
            value={siteAddress}
            onChange={(e) => setSiteAddress(e.target.value)}
            className="w-full px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
          />
          <p className="text-xs leading-5 text-ink-faint">
            Usually the same as the WordPress address. Change it if people read your site somewhere else, for example
            mysite.com while WordPress is at cms.mysite.com. Links to your own pages use this address.
          </p>
        </div>

        {/* Live Connection Test Button & Feedback */}
        <div className="pt-3 border-t border-line/60 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <button
            type="button"
            onClick={onTest}
            disabled={isTesting}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg border border-line bg-surface hover:bg-surface-high font-mono text-xs font-medium text-ink transition-colors disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isTesting ? "animate-spin" : ""}`} />
            <span>{isTesting ? "Testing…" : "Test WordPress connection"}</span>
          </button>

          {testResult && (
            <div className="flex-1 sm:max-w-md" role="status" aria-live="polite">
              {testResult.ok ? (
                <div className="flex items-center gap-2 p-2 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-600 dark:text-emerald-400 text-xs font-mono">
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-500" />
                  <span className="break-words">
                    {testResult.message || "Connection verified successfully!"}
                    {testResult.tested === "saved" ? " (saved credentials)" : ""}
                  </span>
                </div>
              ) : (
                <div className="flex items-center gap-2 p-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-600 dark:text-rose-400 text-xs font-mono">
                  <AlertCircle className="h-4 w-4 shrink-0 text-rose-500" />
                  <span className="break-words">{testResult.error || "Connection failed."}</span>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
