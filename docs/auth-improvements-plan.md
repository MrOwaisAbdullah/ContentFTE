# Console accounts, sign-in and responsiveness: plan and tasks

Status: plan only, nothing built. Decisions already made: accounts live in the database, email goes through Resend,
scope is forgot password, change password, user management, and sessions and security. The password show/hide eye
and the favicon are included. Group F adds navigation and responsiveness fixes (dead-feeling clicks on links and filters).

## Where things stand today

- Logins exist only in the `CONSOLE_USERS` environment variable (name, role, plain or `sha256:` password). Changing a
  password means editing the variable and redeploying.
- The session is a signed cookie (`v1` shared operator or `v2` named user, 7 days). The edge middleware checks only
  the signature and expiry, so removing a user from the variable is the only way to revoke a session.
- There is no email, no reset, no self-service password change, no favicon, and the login field has a lock icon but no
  show/hide toggle.
- The sign-in rate limiter is in memory (5 failures per client, 40 overall, per 15 minutes).

## Design

**The engine owns accounts** (it already owns the database). The console stays stateless and calls the engine with
its existing master key. Password hashing, tokens and email all happen in the engine.

| Piece | Decision |
|---|---|
| Tables (migration 0005) | `console_users` (name, email, role, password hash, disabled, session_version, last_login_at, created_at), `auth_tokens` (user, kind reset or invite, sha256 of the token, expires_at, used_at), `login_events` (name, ok, ip, user agent, reason, at) |
| Password hashing | scrypt from the standard library, per-password salt, constant-time compare. Minimum 12 characters, rejects the user name and a short common-password list |
| Reset and invite links | 32 random bytes, only the hash is stored, single use, reset expires in 30 minutes, invite in 3 days. A reset or password change bumps `session_version` (signs out everywhere) and sends a "your password changed" email |
| No account enumeration | "Forgot password" always answers the same way. At most 3 reset emails per account per hour. Failed sign-ins for one name are also counted in the database (10 in 15 minutes locks it for 15) on top of the existing per-IP limit |
| Email | Resend over HTTPS from the engine. Variables: `RESEND_API_KEY`, `MAIL_FROM` (for example `ContentFTE <no-reply@octively.com>`), `CONSOLE_PUBLIC_URL` (`https://content.octively.com`, used in links). If unset, the engine says so and the owner can copy a one-time link from the Users page instead |
| Session | New token `v3` carries the user's `session_version`. The server checks it against the engine (cached 30 seconds) so disabling a user, changing a role or "sign out everywhere" takes effect within about 30 seconds. The edge middleware still checks signature and expiry only |
| Bootstrap and fallback | Sign-in tries the database first. A name that exists in the database is decided by the database only. A name that does not exist falls back to `CONSOLE_USERS`, so you can always get in. An env user opens Account and chooses "Move my account to the database" (email and new password) |
| Roles | Unchanged: client, reviewer, owner. Only owners manage users. The last active owner cannot be disabled, demoted or deleted |

## Tasks

### A. Quick wins (no accounts needed, can ship first)
1. Favicon set: `app/icon.svg` (the bolt mark), `apple-icon.png` (180), `favicon.ico`, and `metadata.icons`. Add them to the
   middleware matcher exclusions, otherwise the icon URLs redirect to /login.
2. Show/hide password component (eye icon, keeps focus, `aria-pressed`, works on all password fields) used by the login,
   reset and account forms. Replaces the decorative lock icon.
3. Password strength meter (length and variety, no network) for set and change forms.
4. Login page polish: "Forgot password?" link, caps-lock hint, clearer error text.

### B. Engine (Python)
5. Models and migration 0005 for the three tables; migration tested on SQLite and Postgres, no-op when re-run.
6. `lib/accounts.py`: hashing, policy, create and verify user, token create and consume, lockout counters, login events,
   last-owner guard.
7. `lib/mailer.py`: Resend client (timeout, no secrets in logs) and three templates: reset, invite, "password changed".
8. SDK routes under `/sdk/v1/console/` (master key only, never a site key): login, session check, forgot, reset,
   change password, claim (env user to database), users list, invite, update (role, disabled, email), delete,
   sign out everywhere, recent sign-ins.
9. Audit rows for every account change, stamped with the acting operator.
10. Python tests: hashing, token expiry and single use, enumeration sameness, lockout, last-owner guard, role rules,
    mailer with a fake transport, route auth (a site key is refused).

### C. Console (Next.js)
11. Token `v3` in `lib/users.ts`, `lib/session.ts` and `lib/edge-session.ts` (v1 and v2 keep working); async session
    check with the 30-second cache.
12. Sign-in action uses the engine first and the env fallback second; every attempt is logged with IP.
13. Pages: `/login/forgot`, `/login/reset?token=` (also used for invites), `/account` (change password, email,
    sign out everywhere, move env account to the database), `/users` (owner only: invite, role, disable, delete,
    copy reset link, recent sign-ins).
14. Navigation: an Account link on the user card, a Users item for owners.
15. Console tests (node): token v3 parse and tamper, strength meter, show/hide component, safe redirect after reset.

### D. Deploy and docs
16. Pass `RESEND_API_KEY`, `MAIL_FROM`, `CONSOLE_PUBLIC_URL` through `deploy/compose.production.yml` (optional, empty by
    default); add them to `.env.dokploy.example` and `docs/deploy.md`.
17. Guide for the one-time Resend setup: create the account, verify `octively.com` (the DNS records Resend shows), create the
    API key.
18. Update `generate_secrets.py` wording and the first-login steps in the guide: sign in with the env user once, then
    move the account to the database and set a real password.

### F. Navigation and responsiveness (clicks that seem to do nothing)

What I found: every page waits on several uncached engine calls (no-store, up to 15 s each) before it can render. The only
loading skeleton is one shared `loading.tsx` at the top of the console. The sidebar links and the filter controls have
no pending state of their own, and only two files use a transition at all. A change of filter or sort in the address
bar (search params) does not trigger that skeleton, so the page looks frozen and then jumps when the data arrives.

21. Instant click feedback on navigation: a thin top progress bar that starts on click (not on arrival), plus a
    pending state on the clicked sidebar item (dimmed, spinner, `aria-busy`). Use `useLinkStatus` and a transition
    around programmatic `router.push`.
22. Filters and sorts: wrap every filter, tab, pagination and search control in a transition, keep the previous results on
    screen dimmed while the next load runs, and show a small "Updating" badge. Debounce typed search (300 ms).
23. Per-section `loading.tsx` skeletons shaped like each page (Pipeline table, Keywords, Research, Briefs, Media grid,
    Logs, Insights, Sites), and `Suspense` boundaries with a `key` on the filter values so a filter change shows the
    skeleton for just the data area.
24. Faster pages: fetch the independent engine calls of a page in parallel (`Promise.all`), cache the cheap, slow-changing
    ones for a few seconds (site list, engine list, counts for the sidebar badges), and lower the read timeout to
    fail with a clear message instead of hanging.
25. Buttons that run actions (approve, publish, generate, save): disable on click, show a spinner and a progress label, and
    show the result as a toast; no double submits.
26. Keep scroll position and open panels across filter changes; restore the previous page's scroll on Back.
27. Mobile and small-screen pass: collapsible sidebar with a menu button, tables that scroll inside their card, touch-size
    targets (44 px), sticky page header with the site picker, and no horizontal page scroll at 360 px.
28. Accessibility and feel: visible focus rings, `prefers-reduced-motion` respected, skeleton and toast announcements
    for screen readers, consistent empty and error states with a "Try again" button.
29. Measure before and after: record time-to-first-feedback and time-to-content for 6 key navigations (Overview,
    Pipeline, Keywords, Approvals, Publish, Media) on the deployed site; target feedback under 100 ms and no page with
    more than 1.5 s to content on a warm engine.

### G. Move the Google Sheet data into the database (brief for a subagent)

Goal: everything the pipeline kept in the Google Sheet ("ContentSpark" and "ContentSpark_Keywords") also exists in the
Neon database the console reads, so the sheet is no longer the only copy.

Facts already established (read-only checks on 2026-12-21):
- `scripts/backfill_postgres.py` already does this (`--dry-run`, `--site SLUG`). It reads the sheet with `GOOGLE_CREDENTIALS`
  and writes to the `DATABASE_URL` in `.env` (Neon). Do not print either value.
- The sheet had 99 generated posts, 86 published posts, 36 keyword-queue rows, 1,435 model-usage rows, 446 image-log rows, 22
  reviews, 13 performance rows, 90 claim audits and 14 freshness rows. The database site `owaisabdullah-dev` had 78 articles.
- **Do not run the stock script as it is.** Re-importing an article that already exists overwrites its content and can reset
  its status (for example the 3 approved articles back to "generated"). Import only what is missing. A working one-off
  wrapper that skips existing titles is in the session scratchpad (`import_missing.py`; `--apply` writes, no flag counts).
- Rows are attributed to the site `owaisabdullah-dev`. The history tabs de-duplicate on a `sheet_ref`, so a second run adds nothing.

Tasks:
32. DONE (2026-12-21): all rows attributed to `owaisabdullah-dev`; the other 3 sites in the database are test sites.
33. DONE (2026-12-21): missing-only import applied. Articles 78 -> 127, published 75 -> 81, approved 3 -> 3, keywords 46 -> 46,
    audit rows 1,425 -> 2,014, cost rows 30 -> 114. Added 49 articles, 6 published entries, and history rows (usage 405,
    image 205, performance 9, claims 45, freshness 9). One keyword cell of 23,799 characters was skipped (column holds 300).
34. Verify: counts per site (articles, published, approved, keywords), audit and cost rows, that the 3 approved articles are still
    approved, spot-check 5 imported articles in the console (title, body, status, URL).
35. Make the missing-only mode a real option of `scripts/backfill_postgres.py` (`--only-missing`), with a test, so the stock behaviour
    can no longer overwrite console edits by accident.
36. Decide what happens to the sheet afterwards (keep as read-only archive, or stop writing to it with `SHEETS_ENABLED=0`).

### E. Verification and rollout
30. Full Python suite and console `tsc`, `npm test` and `next build`; a real browser pass over sign in, forgot, reset,
    invite, change password, disable, sign out everywhere.
31. One PR to `master`; after deploy, test a real reset email to your own address.

## Order of work
A and F need no engine changes and fix what you feel every day, so they ship first. Then B and C together, since the
console needs the engine routes. D and E last. Suggested PRs: (1) quick wins and responsiveness (A, F), (2) accounts and
email (B, C, D).

## Risks and open points
- Resend needs `octively.com` DNS verification before it will send from that domain; until then it only sends to your own
  address from its test sender.
- The 30-second session cache means a disabled user can still act for up to 30 seconds.
- If the engine is unreachable, database users cannot sign in (env users still can). Acceptable, since the console is
  unusable without the engine anyway.
- Two-factor sign-in is out of scope for this pass; it fits on top of the same tables later.
