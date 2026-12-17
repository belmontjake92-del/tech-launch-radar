# Tech Launch Radar

Watches every Pump.fun, Raydium LaunchLab (Bonk.fun) and Meteora DBC (Bags, Believe…) launch as it happens, measures how much of the supply was bundled in block 0
(Jito bundles and same-slot buys), and flags the **tech** launches with a short brief of what each coin is.
Alerts go to a password-protected web UI on Vercel (stored in Supabase) and, optionally, to Discord.
The bot runs on Railway.

```
Pump.fun / Raydium LaunchLab / Meteora DBC create (one Helius websocket each)
  -> early-buy analysis: dev buy, Jito bundle, buys in blocks 0-5 -> launch type
  -> metadata + tech check (Claude, or keywords without a key)
  -> web UI (/api/ingest)  +  Discord webhook
```

## Layout

| Path | What it is |
| --- | --- |
| `bundlebot.py` | The live bot |
| `tech.py` | Pre-filter, Claude grading and the coin brief |
| `peek.py` | Bounded fetch of a coin's website text and GitHub stats |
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
| block-0 bundle | A Jito bundle carried buys, 2+ other wallets bought in the creation block, or one wallet took 5%+ of supply there |
| early cluster | 3+ other wallets bought 5%+ of supply in blocks 0-5 (about 2 seconds) |
| big dev buy | Dev buy of 20-75% (fee-exempt bag) |
| clean | None of the above |

## What gets through

1. The launch has an early-buy pattern. A clean launch still goes on if it has strong project signals
   (quality `CLEAN_MIN_QUALITY`, default 3), but it is kept only if Claude grades it **high-end** or **solid** (`CLEAN_GRADES`).
   `INCLUDE_CLEAN=1` treats clean launches like the rest.
2. It is not a copy: the same name within 24 hours is skipped.
3. Cheap pre-filter (`tech.py`): a real tech word, signs of a project (own site, GitHub repo, X account,
   real description; `MIN_QUALITY`, default 2), and no noise (tweet-bot deploys, "Official" impersonation).
4. Claude Opus reads the coin, a text snapshot of its website (`peek.py`) and its GitHub stats, and grades it
   high-end / solid / low-effort / not-tech. Only high-end and solid go out, with a plain brief and red flags.

Website and GitHub fetches use launcher-supplied URLs, so `peek.py` allows only public IPs (checked on every
redirect), 6 second timeouts and 400 KB reads, and passes only text to the model.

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
| `INCLUDE_CLEAN` | Optional: `1` also checks launches with no early-buy pattern |
| `MIN_QUALITY` | Optional, default 2: project signals needed before Claude is asked |
| `CLEAN_MIN_QUALITY` | Optional, default 3: project signals a clean launch needs before Claude is asked |
| `LAUNCHPADS` | Optional, default `pump.fun,raydium,meteora`: which launchpads to watch |
| `CLEAN_GRADES` | Optional, default `high-end,solid`: grades a clean launch needs to be kept |
| `SOLO_BLOCK0_PCT` | Optional, default 5: one wallet taking this % of supply in the creation block counts as a block-0 bundle |
| `SITE_MIN_HITS` | Optional, default 2: specific tech words a coin's own site needs when its description has none |
| `SERIES_MIN` / `CREATOR_MAX` | Optional, default 3 / 3: numbered-ticker series and per-wallet launches in a day before coins are skipped as spam |
| `GRAD_WATCH` | Optional, default 1: pre-graduation big-buy alerts (adds a Pump.fun trade feed; LaunchLab trades are already in the Raydium feed) |
| `GRAD_MIN_BUY_PCT` / `GRAD_MIN_PROGRESS` | Optional, default 3 / 50: one buy of at least this % of supply, with the bonding curve at least this % sold after it |
| `GRAD_MIN_AGE_H` / `GRAD_QUIET_MAX` | Optional, default 12 / 40: coin at least this many hours old, with at most this many transactions in the 24h before the buy |
| `GRAD_TECH_ONLY` | Optional, default 0: 1 = big-buy alerts only for coins Claude calls tech (0 alerts any coin, still dropping serious red flags) |
| `GRAD_COOLDOWN_H` | Optional, default 6: one big-buy alert per coin per this many hours |

Logs: the service's Deployments -> View logs. A rejected Helius key logs "Helius rejected the API key"
and the bot stops after a few restarts: fix the variable and redeploy.

`deploy/tech-radar.service` is still there if you ever move the bot to your own Linux server.

Security notes:
- Coin names, descriptions and links are written by whoever launched the coin. The API keeps only typed,
  length-capped fields and http(s) links; the UI renders text with `textContent` only; a strict CSP blocks
  inline scripts. Claude is told to treat coin text as data, not instructions.
- Login is rate limited (8 tries per IP per 15 minutes) and sets an HttpOnly, Secure, SameSite=Strict cookie.
- The site sends `noindex` and is not meant to be public.

## Pre-graduation big buys

An old, quiet coin that is already well up its bonding curve suddenly takes one large buy, and trading bots tail it
straight into graduation. Example: TRAORÉ (Raydium LaunchLab via StonkFun) launched Sep 30 with a 47% dev buy split
across six wallets, sat at ~66% of its curve for a month, took a 6.7% buy on Oct 30 (curve 66% -> 74%), bots followed
within seconds and it graduated 21 minutes later. `gradwatch.py` decodes every Pump.fun and LaunchLab trade from its
logs for free, and only buys that pass the size and curve checks cost RPC calls (age, quietness, top holders,
metadata) and one Claude call for the brief. Meteora DBC trades are not watched yet.
