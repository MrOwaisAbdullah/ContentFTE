// Step-by-step help for everything that is done outside this console. The same text is used inside the setup steps
// (closed or open under the form it belongs to) and on the Guides page. Safe on the server and in the browser.
import type { ReactNode } from "react";
import { ExternalLink } from "lucide-react";
import { RECEIVER_SAMPLE, wpAuthorizeUrl } from "@/lib/guides";
import { BTN_GHOST } from "@/lib/ui";
import { CopyText } from "./copy-text";

function Out({ href, children, button = false }: { href: string; children: ReactNode; button?: boolean }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={button ? `touch-h ${BTN_GHOST}` : "font-medium text-accent underline underline-offset-2"}
    >
      {children}
      {button ? <ExternalLink className="h-3.5 w-3.5" aria-hidden /> : null}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}

function Steps({ children }: { children: ReactNode }) {
  return <ol className="list-decimal space-y-2 pl-5 text-sm leading-6 text-ink-dim marker:font-semibold marker:text-ink">{children}</ol>;
}

function Trouble({ items }: { items: [string, ReactNode][] }) {
  return (
    <details>
      <summary className="cursor-pointer py-3 text-sm sm:py-0.5 font-medium text-ink">Questions and problems</summary>
      <dl className="space-y-2 pt-2 text-sm leading-6">
        {items.map(([problem, fix]) => (
          <div key={problem}>
            <dt className="font-medium text-ink">{problem}</dt>
            <dd className="text-ink-dim">{fix}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

export function WordPressGuide({ siteUrl = "" }: { siteUrl?: string }) {
  const link = wpAuthorizeUrl(siteUrl);
  return (
    <div className="space-y-4">
      <p className="text-sm leading-6 text-ink-dim">
        An application password lets this console send posts to WordPress without your login password. You can remove it
        in WordPress at any time.
      </p>
      <Steps>
        <li>Sign in to WordPress with an Editor or Administrator account.</li>
        <li>
          {link ? (
            <>
              Open the page below and approve ContentFTE.
              <span className="mt-2 block">
                <Out href={link} button>Create the password in WordPress</Out>
              </span>
            </>
          ) : (
            <>
              Open Users, then Profile, and scroll to Application Passwords. Type ContentFTE as the name and add it.
            </>
          )}
        </li>
        <li>WordPress shows the new password once. Copy it and paste it in the application password field.</li>
        <li>Enter the username of the same account, test the connection, then save.</li>
      </Steps>
      {link ? (
        <p className="text-sm leading-6 text-ink-dim">
          You can also do it by hand: in WordPress open Users, then Profile, and scroll to Application Passwords.
        </p>
      ) : null}
      <Trouble
        items={[
          [
            "There is no Application Passwords section",
            "The site needs WordPress 5.6 or newer and an https address. A security plugin can also switch it off: look for application passwords in its settings.",
          ],
          [
            "The test says the password was refused",
            "Your normal login password does not work here. Check the username, then create a new application password and paste it again.",
          ],
          [
            "The password is right but it is still refused",
            "Some hosts remove the sign-in details before WordPress sees them. Ask your host to let the Authorization header through.",
          ],
        ]}
      />
    </div>
  );
}

export function GeminiGuide() {
  return (
    <div className="space-y-4">
      <p className="text-sm leading-6 text-ink-dim">Gemini is the Google AI service that writes the posts. You need a Google account.</p>
      <Steps>
        <li>
          Open <Out href="https://aistudio.google.com/apikey">Google AI Studio, API keys</Out> and sign in.
        </li>
        <li>Press Create API key. If it asks for a project, keep the one it suggests.</li>
        <li>Copy the key and paste it in the Gemini API key field.</li>
        <li>Test the key, then save.</li>
      </Steps>
      <Trouble
        items={[
          ["The test fails right after you made the key", "A new key can take up to a minute to start working. Wait a moment and test again."],
          [
            "Writing stops because the limit is reached",
            "Google counts limits for each project, not for each key. To give a site its own limit, make its key in a different project.",
          ],
        ]}
      />
    </div>
  );
}

export function PicturesGuide() {
  return (
    <div className="space-y-4">
      <p className="text-sm leading-6 text-ink-dim">
        Pictures are made with Cloudflare Workers AI. You connect it once and every site uses it. You need a Cloudflare
        account.
      </p>
      <Steps>
        <li>
          Open <Out href="https://dash.cloudflare.com/?to=/:account/ai/workers-ai">Workers AI in Cloudflare</Out> and sign in.
        </li>
        <li>Choose Use REST API.</li>
        <li>Press Create a Workers AI API Token, then Create API Token, and copy the token.</li>
        <li>Copy the Account ID shown on the same page.</li>
        <li>Paste both in the picture service fields and save.</li>
      </Steps>
      <Trouble
        items={[
          [
            "The token is refused",
            "A token you made by hand needs two permissions: Workers AI Read and Workers AI Edit. The button on the Workers AI page adds them for you.",
          ],
          [
            "You would rather use stock photos",
            "Those come from Pexels, which is not giving out new keys at the moment. If you already have a Pexels key, add it on the AI & engine page.",
          ],
        ]}
      />
    </div>
  );
}

export function WebSearchGuide() {
  return (
    <div className="space-y-4">
      <p className="text-sm leading-6 text-ink-dim">
        Before a post is written, one web search finds pages it can use and link as sources. Without it, posts have no
        outside sources. The search service is Tavily. You connect it once and every site uses it.
      </p>
      <Steps>
        <li>
          Open <Out href="https://app.tavily.com">Tavily</Out> and make a free account. The free plan has 1,000 searches a month.
        </li>
        <li>Copy the API key shown there.</li>
        <li>Paste it in the Tavily key field, in a site&apos;s setup or under AI &amp; engine, and save.</li>
      </Steps>
    </div>
  );
}

export function SearchConsoleGuide() {
  return (
    <div className="space-y-4">
      <p className="text-sm leading-6 text-ink-dim">
        Google gives a program its own login, called a service account. You download it once as a file, paste it here,
        and give its address permission to read your sites.
      </p>
      <Steps>
        <li>
          Open <Out href="https://console.cloud.google.com/projectcreate">Google Cloud</Out> and make a project (any name).
        </li>
        <li>
          Switch on the{" "}
          <Out href="https://console.cloud.google.com/apis/library/searchconsole.googleapis.com">Google Search Console API</Out>{" "}
          for that project.
        </li>
        <li>
          Open <Out href="https://console.cloud.google.com/iam-admin/serviceaccounts">Service accounts</Out> and create one. It
          needs no roles.
        </li>
        <li>Open it, choose Keys, then Add key, Create new key, JSON. A file downloads.</li>
        <li>Open the file, copy everything in it, paste it in the box and save.</li>
        <li>
          In <Out href="https://search.google.com/search-console">Search Console</Out>, open your site, then Settings, then Users
          and permissions, and add the service account&apos;s email address. Restricted access is enough.
        </li>
      </Steps>
      <Trouble
        items={[
          ["Google will not let you create a key", "A company Google account can forbid it. Use a personal Google account, or ask your administrator."],
          ["Keep the file private", "Delete the download once it is saved here."],
        ]}
      />
    </div>
  );
}

export function OwnSiteGuide() {
  return (
    <div className="space-y-4">
      <p className="text-sm leading-6 text-ink-dim">
        For a site made with Next.js, Astro, Laravel or anything else that is not WordPress. Someone who can change the
        site&apos;s code has to do the first step. When you publish, the finished post is sent to an address on that site.
      </p>
      <Steps>
        <li>Send the code to whoever built the site. It receives a post and checks that it really came from here.</li>
        <li>They tell you the address, for example https://your-site.com/api/contentfte.</li>
        <li>Enter that address in the site&apos;s Connect step and press Make a secret. Send them the secret to save as CONTENTFTE_SECRET.</li>
        <li>Send a test message. When it says your website answered, save.</li>
      </Steps>
      <CopyText text={RECEIVER_SAMPLE} label="Copy the code for your developer" />
      <details>
        <summary className="cursor-pointer py-3 text-sm sm:py-0.5 font-medium text-ink">See the code (Next.js)</summary>
        <pre tabIndex={0} aria-label="Code for your developer" className="mt-2 max-h-80 overflow-auto rounded-lg border border-line bg-page p-3 font-mono text-xs leading-5 text-ink">
          <code>{RECEIVER_SAMPLE}</code>
        </pre>
      </details>
      <Trouble
        items={[
          ["The site was offline when you published", "The post is kept and sent again later. The same post can arrive twice, so update it by article_id."],
          [
            "The site should fetch the posts itself",
            "Create an API key for the site instead. This only works when your ContentFTE engine has a public web address, so ask whoever hosts it.",
          ],
        ]}
      />
    </div>
  );
}

export function DiscordGuide() {
  return (
    <div className="space-y-4">
      <p className="text-sm leading-6 text-ink-dim">Get a message in a Discord channel when a draft is ready or a post is published.</p>
      <Steps>
        <li>On a computer, open your Discord server, then Server Settings, then Integrations.</li>
        <li>Create a webhook and choose the channel that should get the messages.</li>
        <li>Copy the webhook URL and paste it in the site&apos;s settings, under Search &amp; alerts.</li>
        <li>Choose which messages you want, then save.</li>
      </Steps>
      <Trouble
        items={[
          ["You do not see Integrations", "You need the Manage Webhooks permission on that server. Ask the person who owns it."],
          ["Keep the address private", "Anyone who has it can post in that channel."],
        ]}
      />
    </div>
  );
}

/** A guide folded away under the form it belongs to. Open it by default only while the thing is still missing. */
/** `here`: shown on the page that has the address and the key form. */
export function AssistantGuide({ here }: { here?: { address: string } }) {
  return (
    <div className="space-y-4">
      {here ? null : (
        <p className="text-sm leading-6 text-ink-dim">
          An assistant such as Claude, ChatGPT, Gemini, Grok or Muse can find topics, prepare briefs and judge drafts here.
          ContentFTE writes, and only you approve and publish. It is optional.
        </p>
      )}
      <Steps>
        <li>{here ? "Create a key below and copy it." : "Create a key on the AI & engine page, under Connect an assistant, and copy it."}</li>
        <li>
          In your app, open its connector settings, add your own connector (some apps call it an MCP server) and paste{" "}
          {here?.address ? "the address above" : here ? "the address, which appears here once the online part is on" : "the address from the same page"}.
        </li>
        <li>The app opens a ContentFTE page. Enter the key there.</li>
        <li>Try it: &quot;Use ContentFTE. Find five topics worth writing for my site.&quot;</li>
      </Steps>
      <Trouble
        items={[
          [
            "The app asks for a key and opens no page",
            "Enter the key there. If it wants a header, the name is Authorization and the value is the word Bearer, a space, and the key.",
          ],
          ["ChatGPT has no place for my own connector", "Use ChatGPT on the web and switch on developer mode in its connector settings. This depends on your plan."],
          ["There is no address yet", "The online part is off until your server has two settings. The deployment guide (docs/deploy.md) has them under Outside assistants."],
          [
            "ContentFTE is on my own computer",
            <>
              Then you need no address and no key. For Claude Code, run this in the ContentFTE folder (on a Mac the first path is
              .venv/bin/python):{" "}
              <code className="break-all font-mono text-xs text-ink">claude mcp add contentfte -- .venv/Scripts/python mcp_server/editor.py</code>
            </>,
          ],
          ["It cannot open websites", "It then uses its own web search. Search volumes it cannot see stay unknown; it must not guess them."],
        ]}
      />
    </div>
  );
}

export function HowTo({ title, open = false, children }: { title: string; open?: boolean; children: ReactNode }) {
  return (
    <details open={open} className="rounded-xl border border-line bg-surface/20 px-4 py-3">
      <summary className="cursor-pointer py-3 text-sm sm:py-0.5 font-semibold text-ink">{title}</summary>
      <div className="pb-1 pt-3">{children}</div>
    </details>
  );
}
