"""Sends tech alerts and a heartbeat to the web UI (SITE_URL + INGEST_SECRET in .env)."""
import json
import os
import time
import urllib.error
import urllib.request

import rpc  # noqa: F401  (loads .env)

SITE_URL = os.environ.get("SITE_URL", "").rstrip("/")
SECRET = os.environ.get("INGEST_SECRET", "")
ENABLED = SITE_URL.startswith("https://") and len(SECRET) >= 32


def _post(body: dict) -> bool:
    if not ENABLED:
        return False
    req = urllib.request.Request(f"{SITE_URL}/api/ingest", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {SECRET}",
                                  "User-Agent": "tech-launch-radar-bot"})
    for attempt in range(3):
        try:
            urllib.request.urlopen(req, timeout=10).read()
            return True
        except urllib.error.HTTPError as e:
            if e.code in (401, 400):
                print(f"site rejected the post (HTTP {e.code}) - check INGEST_SECRET", flush=True)
                return False
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(1 + attempt)
    return False


def post_alert(coin: dict, b: dict, verdict: dict) -> bool:
    return _post({"type": "alert", "alert": {
        "mint": coin["mint"], "ts": int(time.time() * 1000),
        "name": coin.get("name"), "symbol": coin.get("symbol"),
        "what_it_is": verdict.get("what_it_is"), "built_vs_promised": verdict.get("built_vs_promised"),
        "category": verdict.get("category"), "grade": verdict.get("grade"), "red_flags": verdict.get("red_flags"), "serious_flags": verdict.get("serious_flags"), "reason": verdict.get("reason"), "method": verdict.get("method"),
        "bundle_pct": b.get("bundle_pct"), "jito": b.get("jito"), "bundle_txs": b.get("bundle_txs"),
        "tip_sol": b.get("tip_sol"), "jito_bundle_pct": b.get("jito_bundle_pct"), "dev_pct": b.get("dev_pct"),
        "dev_sol": b.get("dev_sol"), "block0_buyers": b.get("block0_buyers"), "bundle_sol": b.get("bundle_sol"),
        "early_buyers": b.get("early_buyers"), "early_pct": b.get("early_pct"), "early_sol": b.get("early_sol"),
        "launch_type": b.get("launch_type"), "labels": b.get("labels"), "launchpad": coin.get("launchpad", "pump.fun"),
        "twitter": coin.get("twitter"), "website": coin.get("website"), "telegram": coin.get("telegram"), "image": coin.get("image"), "grad": b.get("grad"),
    }})


def post_heartbeat(stats: dict) -> bool:
    return _post({"type": "heartbeat", "heartbeat": stats})
