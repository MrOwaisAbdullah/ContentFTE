# Eval Gates

## The 90+ gate
- Nothing publishes below **90/100**. Sub-scores: accuracy, depth, SEO, voice, originality, **citability**.
- **Hard rule:** no article publishes if **any sub-score < 80**, even when the overall score is 90+.
- **Zero P0 issues** — examples: broken links, false/unsupported claims, unsupported first-hand-experience claims. P0s block regardless of score.
- Missing schema or missing FAQPage markup is **not** a P0 blocker (warnings only). FAQPage JSON-LD is optional; FAQ rich results ended in May 2026. Emit valid Article schema from real data; warn if absent.

## Falsifiable guidance
- Every critic recommendation must carry: (a) the observation it rests on, (b) **"how would we know this failed?"**, (c) a leading indicator to watch.
- **Why:** Vague feedback ("make it more engaging") is unactionable. Falsifiable feedback tells the revision agent exactly what to change and how to verify it.
- **Rule:** Guidance without a fail-check is rejected and regenerated.

## Fact-check BEFORE eval
- Fact-checking is a **discrete gate before** the frontier eval: extract every stat/claim → verify against cited sources → fix or cut.
- **Why:** The critic should never spend tokens scoring unverified claims. Draft → fact-check → eval, in that order.

## Brand files auto-loaded
- Brand DNA is injected at the **system-prompt level** for brief, draft, eval, and image-prompt agents — never an optional parameter.
- **Why:** Voice drift happens when voice is "available" but not mandatory.

## Revision loop
- Eval → revision → re-eval, up to **3 iterations**. Below 90 after 3 rounds: escalate to human, don't publish.
- Log every run: model IDs, costs, scores, revision count, publish decision.

## YMYL topics (health, finance, legal, safety, major life decisions)
- Apply **stricter source standards**: primary/official sources (regulators, peer-reviewed research, medical/financial institutions), current dates, and clear attribution. Avoid unsupported absolute claims and anecdotal evidence as proof.
- Require **named expert or qualified human review** (e.g. medically reviewed by, financial professional review) where the topic warrants it; never present unreviewed content as expert advice.
- **No unreviewed publish:** YMYL drafts need human review and approval before publishing, even if automated scores pass. Add disclaimers where appropriate (not medical/financial advice) and disclose limitations.
- **Gate behavior (enforced in `lib/ymyl.py`):** a detected YMYL topic cannot be approved without a named reviewer on the article (`meta.reviewed_by`), and lacks-disclaimer is a warning; `YMYL_MODE=warn|off` relaxes it. Treat unsupported YMYL claims as P0; require review metadata/approval before publish; warn when sources are weak or outdated.

## Honest dates and evidence
- Do not accept a `dateModified` bump without a substantive content diff; flag it.
- First-hand experience claims ("I tested…", "in our work…") require owner evidence or voice-note support; otherwise they block or warn per the experience gate (`lib/experience.py`).
