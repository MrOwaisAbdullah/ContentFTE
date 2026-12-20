# Deploying, and who does what

Two people may be involved, and they need different things.

**The person who hosts the engine** (has the server, Docker or a shell) sets up the machine ONCE. They only need a
few values, because everything else is set in the console afterwards:

| Setting | What it is |
|---|---|
| `DATABASE_URL` | a Postgres database (Neon, or the Postgres container from `docker-compose.yml`) |
| `SDK_MASTER_KEY` | any long random string; the console uses the same value as `ENGINE_API_KEY` |
| `SECRETS_KEY` | a Fernet key that encrypts every key saved in the console. Back it up apart from the database |
| console: `SESSION_SECRET`, `CONSOLE_USERS` | the console's own login |

With Docker: copy `.env.example` to `.env`, fill the START HERE block, then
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
| `jobs` | retries failed deliveries every 5 minutes; daily alerts and a database backup |
| `postgres` | local database (`--profile db`) |
| `router-N` | optional: a gemini-free-router per site key (`--profile own-keys`), for hosts who want one |

## Notes

* A key saved in the console replaces the server's value of the same name; removing it brings the server's value back.
* Google counts the Gemini free tier per Google Cloud project, not per key. Use a key from the account that owns each
  site. A router spreads one key's quota over models; it does not create quota.
* A site with its own key and no router: the engine counts free-tier use locally across all sites, so it can pause a
  site a little earlier than necessary. It never sends one site's calls on another site's key.
* The API rate limit is counted per engine worker process (2 workers), so a key can make up to twice its limit.
* The Docker files are not built in this repository's CI: run `docker compose build` once and read the output.
