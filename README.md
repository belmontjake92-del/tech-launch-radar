# Tech Launch Radar

Watches every Pump.fun launch as it happens, measures how much of the supply was bundled in block 0
(Jito bundles and same-slot buys), and flags the **tech** launches with a short brief of what each coin is.
Alerts go to a password-protected web UI on Vercel and, optionally, to Discord.

```
Pump.fun create (Helius websocket)
  -> block-0 bundle analysis (Jito API + same-slot buys)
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
| `deploy/tech-radar.service` | systemd unit for running the bot on a server |
| other `*.py` | One-off research scripts from the wallet study |

## Run the bot on a server (Ubuntu/Debian)

```bash
sudo useradd --system --create-home --home-dir /opt/tech-radar radar
sudo -u radar git clone <this repo> /opt/tech-radar
cd /opt/tech-radar
sudo -u radar python3 -m venv .venv
sudo -u radar .venv/bin/pip install -r requirements.txt
sudo -u radar cp .env.example .env && sudo chmod 600 .env   # then fill in the keys
sudo -u radar .venv/bin/python bundlebot.py --dry-run        # check it sees launches, Ctrl+C
sudo cp deploy/tech-radar.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now tech-radar
journalctl -u tech-radar -f
```

If Helius rejects the key the bot exits with code 2 and systemd leaves it stopped: fix `.env`, then
`sudo systemctl restart tech-radar`.

## The web UI (Vercel)

Vercel project root is `web/`. It needs these environment variables:

| Variable | What |
| --- | --- |
| `VIEW_PASSWORD` | The password to open the site (12+ characters) |
| `SESSION_SECRET` | Random, 32+ characters; signs the login cookie |
| `INGEST_SECRET` | Random, 32+ characters; the bot sends it to post alerts. Same value as `INGEST_SECRET` in the bot's `.env` |
| `KV_REST_API_URL`, `KV_REST_API_TOKEN` | Upstash Redis, added by the Vercel marketplace integration |

Security notes:
- Coin names, descriptions and links are written by whoever launched the coin. The API keeps only typed,
  length-capped fields and http(s) links; the UI renders text with `textContent` only; a strict CSP blocks
  inline scripts. Claude is told to treat coin text as data, not instructions.
- Login is rate limited (8 tries per IP per 15 minutes) and sets an HttpOnly, Secure, SameSite=Strict cookie.
- The site sends `noindex` and is not meant to be public.
