# Tech Launch Radar

Watches every Pump.fun launch as it happens, measures how much of the supply was bundled in block 0
(Jito bundles and same-slot buys), and flags the **tech** launches with a short brief of what each coin is.
Alerts go to a password-protected web UI on Vercel (stored in Supabase) and, optionally, to Discord.
The bot runs on Railway.

```
Pump.fun create (Helius websocket)
  -> early-buy analysis: dev buy, Jito bundle, buys in blocks 0-5 -> launch type
  -> metadata + tech check (Claude, or keywords without a key)
  -> web UI (/api/ingest)  +  Discord webhook
```

## Layout

| Path | What it is |
| --- | --- |
| `bundlebot.py` | The live bot |
| `tech.py` | Tech check and the coin brief (what it is, built vs promised) |
| `webui.py` | Posts alerts and a once-a-minute heartbeat to the web UI |
| `rpc.py`, `meta.py` | Helius RPC and coin metadata helpers |
| `web/` | The Vercel site: static UI in `public/`, API in `api/` |
| `supabase/schema.sql` | Database tables and functions |
| `railway.json`, `.python-version` | How Railway runs the bot |
| `deploy/tech-radar.service` | systemd unit for running the bot on a server |
| other `*.py` | One-off research scripts from the wallet study |

## Launch types

Pump.fun charges a fee on buys in a coin's creation block (from Dec 2026); the creator's own buy is exempt.
Each launch gets every label that applies:

| Label | Rule |
| --- | --- |
| instant graduation | Dev buy of 75%+ of supply: the dev bought the whole bonding curve and the coin graduates at once |
| block-0 bundle | A Jito bundle carried buys, or 2+ other wallets bought in the creation block |
| early cluster | 3+ other wallets bought 5%+ of supply in blocks 0-5 (about 2 seconds) |
| big dev buy | Dev buy of 20-75% (fee-exempt bag) |
| clean | None of the above |

Every launch gets a tech check. Tech launches go to the site with their labels; Discord gets only the ones
with a pattern (not clean) unless `ALERT_CLEAN_DISCORD=1`.

## Hosting

```
Railway (bot, bundlebot.py)  --POST /api/ingest-->  Vercel (web/, UI + API)  -->  Supabase (Postgres)
```

The bot never holds a database key: it only knows `INGEST_SECRET`. Only the Vercel API talks to Supabase.

### 1. Supabase (database)

1. Create a project (any region; Frankfurt or London are closest to Ireland).
2. SQL editor -> paste `supabase/schema.sql` -> Run. It creates `alerts`, `heartbeat`, `login_attempts`
   and three functions, with row level security on and no access for the public `anon` key.
3. Project Settings -> API: copy the Project URL and the **secret** key (`sb_secret_...`, or the legacy
   `service_role` key). Never put this key in the browser, the bot or GitHub.

### 2. Vercel (web UI)

Vercel project root is `web/`. Environment variables (mark them Sensitive):

| Variable | What |
| --- | --- |
| `VIEW_PASSWORD` | The password to open the site (12+ characters) |
| `SESSION_SECRET` | Random, 32+ characters; signs the login cookie |
| `INGEST_SECRET` | Random, 32+ characters; the bot sends it to post alerts |
| `SUPABASE_URL` | `https://<project>.supabase.co` |
| `SUPABASE_SECRET_KEY` | The Supabase secret key (`SUPABASE_SERVICE_ROLE_KEY` also works) |

### 3. Railway (the bot)

New project -> Deploy from GitHub repo -> this repo. `railway.json` sets the start command
(`python -u bundlebot.py`, Python from `.python-version`) and restarts on crashes. Variables:

| Variable | What |
| --- | --- |
| `HELIUS_API_KEY` | Helius key (websocket + RPC) |
| `SITE_URL` | `https://tech-launch-radar.vercel.app` |
| `INGEST_SECRET` | Same value as on Vercel |
| `ANTHROPIC_API_KEY` | Optional: Claude briefs instead of keyword matching |
| `DISCORD_WEBHOOK_URL` | Optional: Discord pings too |
| `MIN_BUNDLE_PCT` | Optional, default 0 |
| `ALERT_CLEAN_DISCORD` | Optional: `1` also sends clean tech launches to Discord (the site always gets them) |

Logs: the service's Deployments -> View logs. A rejected Helius key logs "Helius rejected the API key"
and the bot stops after a few restarts: fix the variable and redeploy.

`deploy/tech-radar.service` is still there if you ever move the bot to your own Linux server.

Security notes:
- Coin names, descriptions and links are written by whoever launched the coin. The API keeps only typed,
  length-capped fields and http(s) links; the UI renders text with `textContent` only; a strict CSP blocks
  inline scripts. Claude is told to treat coin text as data, not instructions.
- Login is rate limited (8 tries per IP per 15 minutes) and sets an HttpOnly, Secure, SameSite=Strict cookie.
- The site sends `noindex` and is not meant to be public.
