/* The step tracker and the single "what do I do now" box at the top of the article page. */
import Link from "next/link";
import { ArrowRight, Check, Circle, CircleDot, ExternalLink, Minus, X } from "lucide-react";
import { checkDeliveryAction, decideArticleAction, generateArticleAction, publishArticleAction, stageImagesAction } from "@/actions/articles";
import type { ArticleRun } from "@/lib/engine";
import { needsPictureService, pictureConnection, pictureKeyRefused, plainPictureProblem, type PictureServices } from "@/lib/image-result";
import { setupStepHref } from "../../sites/[slug]/setup-steps";
import { BTN_GHOST, BTN_PRIMARY } from "@/lib/ui";
import { PendingButton } from "@/lib/interactive";
import { isAiKeyProblem, plainFailure, publishChoices, reviewCopy, type Phase, type Step, type StepState, type UpNext } from "./flow";
import { ActionForm, CONFIRM } from "./parts";
import { RunProgress } from "./run-progress";

const STATE: Record<StepState, { icon: typeof Check; word: string; cls: string }> = {
  done: { icon: Check, word: "Done", cls: "border-emerald-500 text-emerald-700 dark:text-emerald-400" },
  current: { icon: CircleDot, word: "Now", cls: "border-accent text-ink font-semibold" },
  failed: { icon: X, word: "Failed", cls: "border-rose-500 text-rose-700 dark:text-rose-400 font-semibold" },
  todo: { icon: Circle, word: "Later", cls: "border-line text-ink-faint" },
  skipped: { icon: Minus, word: "None", cls: "border-line text-ink-faint" },
};

export function StepTracker({ steps }: { steps: Step[] }) {
  return (
    <ol aria-label="Progress" className="grid grid-cols-5 gap-1 sm:gap-2">
      {steps.map((step) => {
        const { icon: Icon, word, cls } = STATE[step.state];
        return (
          <li
            key={step.key}
            aria-current={step.state === "current" || step.state === "failed" ? "step" : undefined}
            className={`min-w-0 border-t-4 pt-2 text-[11px] sm:text-xs ${cls}`}
          >
            <span className="block truncate">{step.label}</span>
            <span className="mt-0.5 flex items-center gap-1">
              <Icon className="h-3 w-3 shrink-0" aria-hidden />
              {word}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

const BIG_PRIMARY = `${BTN_PRIMARY} touch-h`;
const BIG_GHOST = `${BTN_GHOST} touch-h`;

const TITLES: Record<Phase, string> = {
  briefed: "Next: write the article",
  running: "Your article is being written",
  failed: "Writing did not work",
  review: "Next: read it, then approve",
  rejected: "You rejected this article",
  approved: "Next: publish it",
  published: "This article is published",
};

export function Rewrite({ id }: { id: number }) {
  return (
    <ActionForm
      action={generateArticleAction}
      id={id}
      extra={{ regenerate: "1" }}
      className={BIG_GHOST}
      confirmMessage="Write this article again? The current text is replaced and the AI key is used again."
      pendingLabel="Starting…"
    >
      Rewrite
    </ActionForm>
  );
}

function PublishButtons({ articleId, publish }: { articleId: number; publish: ReturnType<typeof publishChoices> }) {
  return [publish.main, publish.other].map((choice, i) =>
    choice ? (
      <form key={choice.mode} action={publishArticleAction}>
        <input type="hidden" name="id" value={articleId} />
        <input type="hidden" name="mode" value={choice.mode} />
        <PendingButton
          className={i === 0 ? BIG_PRIMARY : `${BTN_GHOST} touch-h text-xs`}
          confirmTitle={choice.label}
          confirmMessage={choice.confirm}
          confirmButtonLabel={choice.mode === "publish" ? "Publish live" : "Send it"}
          confirmVariant="primary"
          pendingLabel="Publishing…"
        >
          {choice.label}
        </PendingButton>
      </form>
    ) : null,
  );
}

export function NextAction({
  phase,
  articleId,
  siteSlug,
  hasContent,
  needsReview,
  toFix,
  siteType,
  publishMode,
  run,
  hasImages,
  pictures,
  liveUrl,
  editUrl,
  wpDraft,
  publishError,
  next,
  rejection,
  asked = [],
}: {
  phase: Phase;
  articleId: number;
  siteSlug: string;
  hasContent: boolean;
  needsReview: boolean;
  /** How many points block approval. */
  toFix: number;
  /** "" when the site could not be read. */
  siteType: string;
  publishMode: string;
  run: ArticleRun | null;
  hasImages: boolean;
  /** What is connected now; undefined when it could not be read. */
  pictures?: PictureServices;
  liveUrl: string;
  /** The post in WordPress's own editor, "" when there is none. */
  editUrl: string;
  /** It arrived in WordPress as a draft and nobody has published it there yet. */
  wpDraft: boolean;
  /** Why the site refused the post, "" when it arrived. */
  publishError: string;
  /** The next article that waits for a person, null when there is none. */
  next: UpNext | null;
  /** Why it was rejected, when it was. */
  rejection?: string;
  /** What a send back or a review asked to be changed; the next rewrite does it. */
  asked?: string[];
}) {
  const failure = phase === "failed" && run ? plainFailure(run) : null;
  const lastFailed = phase === "approved" && run?.state === "failed" ? plainFailure(run) : null;

  const review = reviewCopy(toFix, needsReview);
  const publish = publishChoices(siteType, publishMode);
  const imageError = hasImages ? "" : (run?.image_error ?? "");
  const connection = pictureConnection(pictures);
  const noPictures = needsPictureService(imageError) && !connection.ready;
  // Unknown ("" when the site could not be read) keeps the WordPress wording, as most sites are.
  const wordpress = !siteType || siteType === "wordpress";

  return (
    <section id="next-action" aria-labelledby="next-action-title" className="scroll-mt-24 rounded-xl border-2 border-accent/50 bg-card p-4 sm:p-5">
      <h2 id="next-action-title" className="mb-2 text-base font-semibold text-ink">
        {phase === "review"
          ? review.title
          : phase === "published" && publishError
            ? "The article did not reach your site"
            : phase === "published" && wpDraft
              ? "Next: publish the draft in WordPress"
              : TITLES[phase]}
      </h2>

      {phase === "briefed" ? (
        <div className="space-y-3">
          <p className="text-sm text-ink-dim">
            Check the brief below. Then start: the text and pictures are made for you in a few minutes.
          </p>
          <ActionForm action={generateArticleAction} id={articleId} className={BIG_PRIMARY} pendingLabel="Starting…">
            Write this article
          </ActionForm>
        </div>
      ) : null}

      {phase === "running" && run ? <RunProgress articleId={articleId} initial={run} /> : null}

      {failure ? (
        <div className="space-y-3">
          <div className="space-y-1 text-sm">
            <p className="text-ink">{failure.message}</p>
            <p className="text-ink-dim">{failure.next}</p>
            {hasContent ? <p className="text-ink-dim">Your earlier draft is still below.</p> : null}
          </div>
          {failure.detail ? (
            <details className="text-xs text-ink-faint">
              <summary className="cursor-pointer">Technical details</summary>
              <p className="mt-1 break-words">{failure.detail}</p>
            </details>
          ) : null}
          <div className="flex flex-wrap items-center gap-2">
            {isAiKeyProblem(run?.code) ? (
              <Link
                href={siteSlug ? `/sites/${encodeURIComponent(siteSlug)}/settings?tab=ai` : "/sites"}
                className={BIG_PRIMARY}
              >
                Fix the AI key
              </Link>
            ) : null}
            {failure.existingId ? (
              <Link href={`/articles/${failure.existingId}`} className={BIG_PRIMARY}>
                Open that article
              </Link>
            ) : null}
            <ActionForm
              action={generateArticleAction}
              id={articleId}
              extra={hasContent ? { regenerate: "1" } : undefined}
              className={isAiKeyProblem(run?.code) || failure.existingId ? BIG_GHOST : BIG_PRIMARY}
              confirmMessage={hasContent ? "Try the rewrite again? The current text is replaced." : undefined}
              pendingLabel="Starting…"
            >
              Try again
            </ActionForm>
          </div>
        </div>
      ) : null}

      {phase === "review" ? (
        <div className="space-y-3">
          <p className="text-sm text-ink-dim">{review.text}</p>
          {asked.length ? (
            <div className="text-sm text-ink">
              <p className="font-medium">Asked to be changed. Press Rewrite to do it:</p>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {asked.map((line) => (
                  <li key={line} className="break-words">{line}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {imageError ? (
            <p className="text-sm text-ink">
              {noPictures
                ? `The text is ready. It has no pictures, because ${connection.why}.`
                : needsPictureService(imageError)
                  ? "The text is ready. Pictures can be made now, because the picture service is connected."
                  : `The text is ready, but the pictures could not be made: ${plainPictureProblem(imageError)}.`}
            </p>
          ) : null}
          <div className="flex flex-wrap items-center gap-2">
            <Link href={`/articles/${articleId}#decision`} className={BIG_PRIMARY}>
              {review.button}
            </Link>
            {noPictures && siteSlug ? (
              <Link href={setupStepHref(siteSlug, "images")} className={BIG_GHOST}>
                {connection.button}
              </Link>
            ) : pictureKeyRefused(imageError) ? (
              <Link href="/engine" className={BIG_GHOST}>
                Enter the Cloudflare values again
              </Link>
            ) : null}
            {imageError && !noPictures ? (
              <ActionForm
                action={stageImagesAction}
                id={articleId}
                className={BIG_GHOST}
                confirmMessage={CONFIRM.stageImages}
                pendingLabel="Making pictures…"
              >
                Make the pictures
              </ActionForm>
            ) : null}
            <Rewrite id={articleId} />
          </div>
        </div>
      ) : null}

      {phase === "rejected" ? (
        <div className="space-y-3">
          {rejection ? <p className="break-words text-sm text-ink">Your reason: {rejection}</p> : null}
          <p className="text-sm text-ink-dim">It is not published and nothing is written for it. The text is kept below.</p>
          <ActionForm action={decideArticleAction} id={articleId} extra={{ decision: "reopen" }} className={BIG_GHOST} pendingLabel="Bringing it back…">
            Bring it back
          </ActionForm>
        </div>
      ) : null}

      {phase === "approved" ? (
        <div className="space-y-3">
          <p className="text-sm text-ink-dim">{publish.text}</p>
          {lastFailed ? (
            <p className="text-sm text-ink">
              The last rewrite did not work: {lastFailed.message} The approved text is unchanged.
            </p>
          ) : null}
          <div className="flex flex-wrap items-center gap-2">
            <PublishButtons articleId={articleId} publish={publish} />
            <Rewrite id={articleId} />
          </div>
        </div>
      ) : null}

      {phase === "published" && publishError ? (
        <div className="space-y-3">
          <p className="break-words text-sm text-ink">{publishError}</p>
          <p className="text-sm text-ink-dim">{wordpress ? "Check the WordPress address and password, then send it again." : "Check the connection, then send it again."}</p>
          <div className="flex flex-wrap items-center gap-2">
            <PublishButtons articleId={articleId} publish={publish} />
            <Link
              href={siteSlug ? `/sites/${encodeURIComponent(siteSlug)}/settings?tab=wordpress` : "/sites"}
              className={BIG_GHOST}
            >
              Connection settings
            </Link>
          </div>
        </div>
      ) : null}

      {phase === "published" && wpDraft ? (
        <div className="space-y-3">
          <p className="text-sm text-ink-dim">
            It is saved on your site as a draft, so visitors cannot see it yet. Open it in WordPress, read it and press
            Publish there. This page notices within an hour, or press Check now.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            {editUrl ? (
              <a href={editUrl} target="_blank" rel="noreferrer" className={BIG_PRIMARY}>
                Open the draft in WordPress <ExternalLink className="h-3.5 w-3.5" aria-hidden />
                <span className="sr-only">(opens in a new tab)</span>
              </a>
            ) : null}
            <ActionForm action={checkDeliveryAction} id={articleId} className={BIG_GHOST} pendingLabel="Checking…">
              Check now
            </ActionForm>
            <Link href={siteSlug ? `/articles/new?site=${encodeURIComponent(siteSlug)}` : "/articles/new"} className={BIG_GHOST}>
              Write the next article
            </Link>
          </div>
        </div>
      ) : null}

      {phase === "published" && !publishError && !wpDraft ? (
        <div className="space-y-3">
          <p className="text-sm text-ink-dim">
            {wordpress
              ? "It is live on your site."
              : "It was passed on to your website, which shows it in its own way."}
          </p>
          {liveUrl ? null : <p className="text-sm text-ink-dim">There is no link to the post yet.</p>}
          <div className="flex flex-wrap items-center gap-2">
            {liveUrl ? (
              <a href={liveUrl} target="_blank" rel="noreferrer" className={BIG_PRIMARY}>
                Open the post <ExternalLink className="h-3.5 w-3.5" aria-hidden />
                <span className="sr-only">(opens in a new tab)</span>
              </a>
            ) : null}
            <Link href={siteSlug ? `/articles/new?site=${encodeURIComponent(siteSlug)}` : "/articles/new"} className={BIG_GHOST}>
              Write the next article
            </Link>
          </div>
        </div>
      ) : null}

      {next ? (
        <p className="mt-4 flex flex-wrap items-center gap-x-2 border-t border-line/60 pt-3 text-sm text-ink-dim">
          <span>{next.label}:</span>
          <Link href={next.href} className="touch-h inline-flex min-w-0 items-center gap-1 font-medium text-accent hover:underline">
            <span className="truncate">{next.title}</span>
            <ArrowRight className="h-3.5 w-3.5 shrink-0" aria-hidden />
          </Link>
          {next.more > 0 ? <span className="text-ink-faint">and {next.more} more</span> : null}
        </p>
      ) : null}
    </section>
  );
}
