# Deploying, and who does what

Two people may be involved, and they need different things.

**The person who hosts the engine** (has the server, Docker or a shell) sets up the machine ONCE. They only need a
few values, because everything else is set in the console afterwards:

| Setting | What it is |
|---|---|
| `DATABASE_URL` | a Postgres database (Neon, or the Postgres container from `docker-compose.yml`) |
| `SDK_MASTER_KEY` | any long random string; the console uses the same value as `ENGINE_API_KEY` |
| `SECRETS_KEY` | a Fernet key that encrypts every key saved in the console. Back it up apart from the database |
| console: `SESSION_SECRET`, `CONSOLE_USERS` | the console's own login (the first sign-in and an emergency fallback; move it into the database from Account) |
| optional: `RESEND_API_KEY`, `MAIL_FROM`, `CONSOLE_PUBLIC_URL` | account email (password resets, invites). Unset = owners copy one-time links from the Users page |

With Docker: copy `.env.example` to `.env`, fill in DATABASE_URL, SDK_MASTER_KEY, SECRETS_KEY, CONSOLE_SESSION_SECRET and a console login, then
`docker compose --profile db up -d --build` (leave out `--profile db` for a hosted Postgres).
Without Docker: `uv sync --extra migrations`, `uv run alembic upgrade head`, `uv run uvicorn main:app --port 8000`;
then in `console/`: `npm ci`, `npm run build`, `npm start`. Put HTTPS in front of the console.

**The person who only has the console** does everything else there, with no file or server access:

1. **Engine settings**: pick the kind of engine, paste the shared keys (Gemini, OpenRouter, Tavily, Cloudflare,
   Discord), set the default limits each site starts with. Saved encrypted in the engine's database, applied within
   seconds, never shown again. A banner says if the engine has no `SECRETS_KEY`.
2. **Sites -> Add a site**, once per blog, then connect it (WordPress login, or the delivery webhook for a custom
   site).
3. **Sites -> a site -> AI & Limits**: give the site its own Gemini key (or leave it on the shared one) and set its own
   limits.
4. **Sites -> a site -> Site API keys**: a separate key for the site's own website or integration.

## The two kinds of engine

| | **My own sites, a Gemini key each** | **Sites I host for others, one AI key** |
|---|---|---|
| Gemini | each site has its own key | one shared key, ideally paid |
| Default limits | none | per site: $20/month spend, 30 articles/month, 120 API calls/minute |
| A site hits its limit | only that site stops | only that site stops |

Picking a kind on **Engine settings** only fills in starting values; every one stays editable.

## What runs (docker-compose)

| Service | Does |
|---|---|
| `engine` | the API; applies database migrations on every start; runs each site's writing/publishing schedule |
| `console` | the operator UI |
| `jobs` | (local compose only) retries failed deliveries; daily alerts and a database backup. On Dokploy the engine does this itself (`ENGINE_JOBS=1`) |
| `postgres` | local database (`--profile db`) |
| `router-N` | optional: a gemini-free-router per site key (`--profile own-keys`), for hosts who want one |

## Deploying on Dokploy

The Discord bot is a separate Dokploy application and is not touched by this. The engine and the console run as
**one Compose application** that only pulls images (`deploy/compose.production.yml`); GitHub builds the images and
then asks Dokploy to redeploy. The GitHub pipeline stays on GitHub Actions.

**Your steps, in order** (details for each are below):

1. Run `python scripts/generate_secrets.py` once and save its output (a password manager). Add the `SECRETS_KEY` GitHub secret.
2. Run `alembic current` against your Neon database (step 2) and bring it to head.
3. Merge to `master`. The "Deploy engine and console" run builds the two images and publishes them to GHCR.
4. Make the two GHCR packages public, or run `docker login ghcr.io` once on the server (step 4).
5. In Dokploy: Create Service -> Compose -> GitHub, path `deploy/compose.production.yml`, paste the env block, set the
   console domain, Deploy.
6. Add the GitHub secret `DOKPLOY_COMPOSE_ID` (step 5). From now on a merge redeploys by itself.
7. Open the console, sign in, add your keys under Engine settings, then add sites and engines.
8. Optional: add the `DATABASE_URL` GitHub secret so the scheduled pipeline sees the console's settings (step 6).
9. Rotate any key that has ever been exposed (step 8).

**1. Make the secrets** (on your own machine, any Python 3). `.env.dokploy.example` lists every variable to paste.

```
python -c "import secrets; print(secrets.token_urlsafe(48))"                                  # SDK_MASTER_KEY
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"     # SECRETS_KEY
python -c "import secrets; print(secrets.token_urlsafe(48))"                                  # SESSION_SECRET
python -c "import hashlib; print('sha256:' + hashlib.sha256(b'YOUR-LONG-PASSWORD').hexdigest())"   # in CONSOLE_USERS
```

Keep `SECRETS_KEY` somewhere safe, apart from the database. If it is lost, every key saved in the console is
unreadable and has to be entered again.

**2. Check the database once.** Use your hosted Postgres (for example the Neon `DATABASE_URL` in your local `.env`). From a
machine with the repo and that URL in `.env`:

```
uv sync --extra migrations
uv run alembic current
```

| It prints | Do |
|---|---|
| nothing, but the database already has tables | `uv run alembic stamp 0001`, then `uv run alembic upgrade head` |
| `0001` to `0006` | `uv run alembic upgrade head` |
| `0007 (head)` | nothing |
| a connection or SSL error | check `DATABASE_URL` (keep `?sslmode=require` on Neon) |

`stamp` records that the baseline is already in place and changes no table; the upgrade only adds columns and indexes.
On Neon, make a branch first as a free safety copy. `0005` adds the console account tables (`console_users`,
`auth_tokens`, `login_events`) and is a no-op when they already exist; the engine also creates any table it owns on
first start (`engine_profiles`, `platform_settings`).

**3. Publish the images (once).** `.github/workflows/deploy-engine.yml` builds the engine and the console on GitHub
(not on your server) and pushes `ghcr.io/mrowaisabdullah/contentfte-engine` and `.../contentfte-console`. Merge to
`master` (or run the workflow from the Actions tab) so the images exist. Its deploy step is skipped, and the run stays
green, until step 5's secret exists.

**4. Create one Compose application in Dokploy.** Create Service -> **Compose**, provider **GitHub** (your account
connected to Dokploy): repository `ContentFTE`, branch `master`, compose path `deploy/compose.production.yml`. It starts the engine and
the console from the pushed images (pull-only; nothing builds on the server) and routes your domain to the console
through Traefik. Set **Trigger Type** to *On Push* with the watch path `deploy/**` (a compose-file edit redeploys
by itself; code changes redeploy through the GitHub workflow once the images are built, so Dokploy must not react to
every push). Paste the variables from `.env.dokploy.example` into its **Environment** tab. The ones that matter:

| Variable | Value |
|---|---|
| `DATABASE_URL` | your Neon (or other Postgres) URL |
| `SDK_MASTER_KEY`, `SECRETS_KEY` | from `generate_secrets.py` |
| `SESSION_SECRET`, `CONSOLE_USERS` | from `generate_secrets.py` |
| `CONSOLE_DOMAIN` | the domain for the console, e.g. `console.example.com` (point its DNS at the server) |
| `RESEND_API_KEY`, `MAIL_FROM`, `CONSOLE_PUBLIC_URL` | optional account email (see the Resend setup below); leave empty to copy one-time links |

* The engine has no domain and no published port; only the console is reachable. `ENGINE_BASE_URL` and the console's
  `ENGINE_API_KEY` are wired inside the compose file.
* The engine runs `alembic upgrade head` at each start, retries failed deliveries, posts daily alerts and takes
  backups itself, so no third container is needed.
* **Registry login.** The images are private by default. Either make the two packages public (GitHub -> your profile
  -> Packages -> each package -> Package settings -> Change visibility), or log the server in once:
  `docker login ghcr.io -u mrowaisabdullah` with a token that can read packages (the one your bot uses works).
* Optional own-key routers: add `own-keys` to `COMPOSE_PROFILES` and set `ROUTER_1_GEMINI_KEY` (and 2, 3).

**5. Let GitHub redeploy it.** Open the compose in Dokploy and copy its id (it is in the URL). Add the repo secret
`DOKPLOY_COMPOSE_ID` (Settings -> Secrets and variables -> Actions). `DOKPLOY_URL` and `DOKPLOY_API_KEY` already exist.
From then on, a merge that touches the engine or console code builds both images and redeploys the compose.

(The root `docker-compose.yml` is still there for one-machine setups that build locally with
`docker compose up -d --build`; Dokploy uses `deploy/compose.production.yml`.)

**6. Let the GitHub pipeline see the database (optional, but needed for console settings to reach it).** The workflow
reads two repo secrets, Settings -> Secrets and variables -> Actions:

* `DATABASE_URL`: the same connection string as the engine's. **Without it the pipeline runs against an empty local
  SQLite file and cannot see the sites, engines, keys or image settings saved in the console**; it uses only the
  GitHub secrets. Adding it also switches on the database-backed behaviour of the stages that use it (`decay`,
  `serp_drift`, ...), so run one stage by hand from the Actions tab and read its log before relying on it.
* `SECRETS_KEY`: the same value as in Dokploy, so the run can decrypt the keys saved in the console. It does nothing
  without `DATABASE_URL`.

Keep the existing Gemini, Tavily and Cloudflare secrets as the defaults for sites that have none.

**7. First login and move the account to the database.** Open the console and sign in once with the
`CONSOLE_USERS` name (the environment account). Go to **Account** (click your name in the sidebar) and under
**Move this account to the database** enter an email and a real password (12+ characters). After that the user name is
decided by the database only; the env entry remains an emergency fallback only if you keep it and the engine is
unreachable. Then go to **Engine settings**: a green "stored encrypted" banner means `SECRETS_KEY` reached the engine
(amber means it did not). Create an engine, add the shared keys, then assign each site to an engine under Sites -> the
site -> AI & Limits. Owners can invite or manage other users from **Users** (sidebar, Fleet section).

**Optional: turn on account email (Resend).** Password resets and invites can be sent by email; without this, owners
copy a one-time reset/invite link from the Users page instead.

1. Create a free account at [resend.com](https://resend.com) and add your domain under **Domains**.
2. Add the DNS records Resend shows (SPF, DKIM, and DMARC if it asks). Wait until the domain is marked verified. Until
   then Resend only delivers to your own address from its test sender.
3. Under **API Keys**, create a key with sending access.
4. In Dokploy -> the compose application -> **Environment**, set `RESEND_API_KEY`, `MAIL_FROM` (for example
   `ContentFTE <no-reply@yourdomain.com>` on the verified domain) and `CONSOLE_PUBLIC_URL` (for example
   `https://console.example.com`), then redeploy. The engine sends the mail; the console only passes the link base.

**Optional: outside assistants (Claude, ChatGPT, Gemini, Grok, Muse).** A connected assistant can research topics,
prepare briefs, judge drafts and correct them. It can't approve, publish, delete or change a setting. ContentFTE works
the same without it, and this part stays off until you do the following.

1. Choose the address. The console's own domain works (no new DNS record): the proxy sends only the assistant's paths
   (`/mcp` and the sign-in ones) to it. Or point a separate subdomain at the server, for example `assistant.example.com`.
2. In Dokploy -> the compose application -> **Environment**, set `ASSISTANT_DOMAIN` to that domain (no
   `https://`) and `COMPOSE_PROFILES=mcp` (`own-keys,mcp` if you also use the own-key routers). Deploy.
3. In the console open **AI & engine** -> **Connect an assistant**. Create a key, for one site or for all, and copy it.
4. In your app add your own connector with the address shown there, `https://assistant.example.com/mcp`. The app opens a
   ContentFTE page; enter the key there. Apps that ask for a key instead take the same key.

To disconnect, revoke the key on the same page: every app that used it stops at once. To switch the whole part off,
remove `mcp` from `COMPOSE_PROFILES`, deploy, and check that the `assistant` container is gone (Docker can leave a
container running that is no longer listed; stop it in Dokploy if so).

The `assistant` container runs the same image as the engine, but gets only `DATABASE_URL` and its own address: no AI
key, no master key and no `SECRETS_KEY`. The engine itself still has no domain. One key can start 20 articles in 24
hours; `ASSISTANT_DAILY_WRITES` changes that.

| If | Then |
|---|---|
| The address does not open | The domain does not point at the server yet, or `mcp` is not in `COMPOSE_PROFILES` |
| The container stops with "Not started: set ASSISTANT_PUBLIC_URL" | `ASSISTANT_DOMAIN` is empty |
| The app says the key is wrong | Use a key from "Connect an assistant" (it starts with `cfta_`). Site keys and the master key are refused |

Steps for each app are in [assistants.md](assistants.md).

ContentFTE on your own computer needs none of this. In the repository folder, for Claude Code:
`claude mcp add contentfte -- .venv/Scripts/python mcp_server/editor.py` (on Mac and Linux `.venv/bin/python`). It uses
the database in your `.env`; if that is your live one, the assistant works on your live articles.

**8. Rotate any key that has been exposed.** Create the new key at its provider, put it in the GitHub secret, the
Dokploy environment and the console's Engine settings, then delete the old one last.

### Free Neon database

Neon's free plan, per project, has 1 GB of storage, 100 compute hours a month (a compute hour is CU x active hours;
1 CU is about 4 GB of RAM, and the free plan runs 0.25 to 2 CU) and 5 GB of egress
([neon.com/pricing](https://neon.com/pricing)). The paid Launch plan is usage-based and has no hour cap. Storage is not the limit: 83 articles, 4 sites
and about 1,400 audit rows take 10 MB, roughly 15-20 KB per article, so tens of thousands of articles fit. Compute
is: the database sleeps after 5 idle minutes, and a check every few minutes keeps it awake and uses the month up in
about two weeks. That is why the engine polls every 30 minutes on Neon (see Notes). Look at the compute-hours figure
on the project's usage page after the first week; with this setup it should stay well under 100.

### If something is wrong

| You see | Cause and fix |
|---|---|
| Console says "Engine unreachable" and the engine answers 503 | `SDK_MASTER_KEY` is missing on the engine, or differs from the console's `ENGINE_API_KEY` (compose passes the same value to both) |
| Console "Engine unreachable: 500" and "Partial data" | the database predates Alembic or is behind: step 2 |
| Cannot sign in | If the name exists in `console_users`, the database decides: check it is not disabled or locked (10 failures in 15 min; wait 15 min or use a copied reset link). Otherwise `CONSOLE_USERS` must be valid JSON on one line and the password must match; when `CONSOLE_USERS` is set the shared password no longer works |
| No reset/invite emails arrive | `RESEND_API_KEY`, `MAIL_FROM` and `CONSOLE_PUBLIC_URL` are unset or the domain is not verified in Resend; until then use **Create reset link** on the Users page and copy the one-time link |
| "Email is not configured" on Users | Expected when `RESEND_API_KEY` is empty; copy the one-time link instead |
| Engine settings shows the amber banner | `SECRETS_KEY` is not set on the engine; set it and save the keys again |
| Keys saved in the console are ignored by a pipeline run | the GitHub `SECRETS_KEY` is missing or different from the engine's |
| "Invalid Server Actions request" after login | the proxy rewrites the host; list the public hostname under `serverActions.allowedOrigins` in `console/next.config.ts` |
| The GitHub "Deploy engine and console" run fails at a build | open the run's log; the Docker files have only been run in CI, never on this machine |
| Dokploy cannot pull the image | the package is private and the server is not logged in to ghcr.io (see step 4) |
| The console shows "Engine unreachable" | open the compose's logs in Dokploy; the engine container must be healthy before the console starts |

## Notes

* **On a Neon database the engine checks every 30 minutes**, so the writing scheduler reacts in 30-minute steps: a
  post scheduled for 12:00 could go out as late as 12:30. Failed deliveries to a custom site are retried every 30
  minutes too. This is deliberate: the free plan sleeps the database after 5 idle minutes and gives 100 compute hours
  a month, and checking every few minutes would keep it awake and use the month up in about two weeks. Set
  `SCHEDULER_INTERVAL_MINUTES` and `OUTBOX_EVERY_MINUTES` to change it (for a paid plan or another database).

* A key saved in the console replaces the server's value of the same name; removing it brings the server's value back.
* Google counts the Gemini free tier per Google Cloud project, not per key. Use a key from the account that owns each
  site. A router spreads one key's quota over models; it does not create quota.
* A site with its own key and no router: the engine counts free-tier use locally across all sites, so it can pause a
  site a little earlier than necessary. It never sends one site's calls on another site's key.
* The API rate limit is counted per engine worker process (2 workers), so a key can make up to twice its limit.
* The Docker files are not built in this repository's CI: run `docker compose build` once and read the output.
