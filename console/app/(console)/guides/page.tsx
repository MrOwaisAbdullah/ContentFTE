// Guides: how the work goes from start to finish, and help with everything that is set up outside this console.
import Link from "next/link";
import type { ReactNode } from "react";
import { AssistantGuide, DiscordGuide, GeminiGuide, OwnSiteGuide, PicturesGuide, SearchConsoleGuide, WebSearchGuide, WordPressGuide } from "@/components/guides";
import { PageHeader } from "@/lib/ui";

export const metadata = { title: "Guides" };

const FLOW: { title: string; text: string; links: [string, string][] }[] = [
  { title: "Set up", text: "Add your site, connect it and add an AI key. You do this once for each site.", links: [["/sites/new", "Add a site"], ["/sites", "Your sites"]] },
  { title: "Plan", text: "Collect keywords, look at what others wrote, and turn the best ones into briefs.", links: [["/articles/keywords", "Keywords"], ["/articles/research", "Research"], ["/articles/briefs", "Briefs"]] },
  { title: "Write", text: "Start from a brief, or type your own topic. The text and pictures are made in a few minutes.", links: [["/articles/new", "New article"], ["/articles", "Articles"]] },
  { title: "Check", text: "Read the draft, fix what is marked, and approve it.", links: [["/approvals", "Review"]] },
  { title: "Publish", text: "Send the approved post to your site, as a draft or live.", links: [["/publish", "Publish"]] },
];

const GUIDES: { id: string; title: string; body: ReactNode }[] = [
  { id: "wordpress", title: "Connect a WordPress site", body: <WordPressGuide /> },
  { id: "own-site", title: "Connect a site that is not WordPress", body: <OwnSiteGuide /> },
  { id: "gemini", title: "Get a Gemini key", body: <GeminiGuide /> },
  { id: "pictures", title: "Connect the picture service", body: <PicturesGuide /> },
  { id: "web-search", title: "Connect web search for sources", body: <WebSearchGuide /> },
  { id: "search-console", title: "See search results from Google", body: <SearchConsoleGuide /> },
  { id: "assistant", title: "Connect Claude, ChatGPT or another assistant", body: <AssistantGuide /> },
  { id: "discord", title: "Get alerts in Discord", body: <DiscordGuide /> },
];

const LINK = "touch-h inline-flex items-center text-sm font-medium text-accent hover:underline";

export default function GuidesPage() {
  return (
    <div className="mx-auto max-w-4xl space-y-10">
      <PageHeader title="Guides" sub="How the work goes, and help with what you set up on other websites." />

      <section aria-labelledby="flow" className="space-y-4">
        <h2 id="flow" className="text-base font-semibold text-ink">From a new site to a published post</h2>
        <ol className="divide-y divide-line/60 rounded-xl border border-line bg-card">
          {FLOW.map((step, i) => (
            <li key={step.title} className="flex gap-4 p-4">
              <span aria-hidden className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-line font-mono text-xs text-ink-dim">
                {i + 1}
              </span>
              <div className="min-w-0 space-y-1">
                <h3 className="text-sm font-semibold text-ink">{step.title}</h3>
                <p className="text-sm leading-6 text-ink-dim">{step.text}</p>
                <div className="flex flex-wrap gap-x-4">
                  {step.links.map(([href, label]) => (
                    <Link key={href} href={href} className={LINK}>{label}</Link>
                  ))}
                </div>
              </div>
            </li>
          ))}
        </ol>
      </section>

      <nav aria-label="Guides on this page" className="space-y-2">
        <h2 className="text-base font-semibold text-ink">Set up on other websites</h2>
        <ul className="flex flex-wrap gap-x-5 gap-y-1">
          {GUIDES.map((g) => (
            <li key={g.id}>
              <a href={`#${g.id}`} className={LINK}>{g.title}</a>
            </li>
          ))}
        </ul>
      </nav>

      {GUIDES.map((g) => (
        <section key={g.id} id={g.id} aria-labelledby={`${g.id}-title`} className="scroll-mt-24 space-y-4 border-t border-line/60 pt-8">
          <h2 id={`${g.id}-title`} className="text-base font-semibold text-ink">{g.title}</h2>
          {g.body}
        </section>
      ))}
    </div>
  );
}
