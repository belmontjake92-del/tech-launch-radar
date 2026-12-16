"""Live Pump.fun launch watcher: detects block-0 (Jito) bundles, keeps tech launches, pings Discord.

Run:  python bundlebot.py            (live)
      python bundlebot.py --dry-run  (print alerts instead of posting to Discord)
.env: HELIUS_API_KEY, DISCORD_WEBHOOK_URL, optional ANTHROPIC_API_KEY, MIN_BUNDLE_PCT (default 0)
"""
import asyncio
import base64
import json
import os
import struct
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import websockets

import rpc
from meta import fetch_json
from tech import classify
import webui as web_site

PUMP_MINT_AUTHORITY = "TSLvdd1pWpHVjahSpsvCXUbgwsL3JAcvokwaKt1eokM"  # signs every Pump.fun create, no trades
CREATE_EVENT = bytes.fromhex("1b72a94ddeeb6376")
JITO_TIP_ACCOUNTS = {
    "96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5", "HFqU5x63VTqvQss8hp11i4wVV8bD44PvwucfZ2bU7gRe",
    "Cw8CFyM9FkoMi7K7Crf6HNQqf4uEMzpKw6QNghXLvLkY", "ADaUMid9yfUytqMBgopwjb2DTLSokTSzL1zt6iGPaS49",
    "DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWNDXjh", "ADuUkR4vqLUMWXxW9gh6D6L8pMSawimctcNZ5pGwDcEt",
    "DttWaMuVvTiduZRnguLF7jNxTgiMBZ1hyAumKUiL2KRL", "3AVi9Tg9Uo68tJfuvoKvqKNWKc5wPdSSdeBnizKZ6jT",
}
TOTAL_SUPPLY = 1_000_000_000
WS_URL = f"wss://mainnet.helius-rpc.com/?api-key={rpc.KEY}"
WEBHOOK = os.environ.get("DISCORD_WEBHOOK_URL", "")
MIN_BUNDLE_PCT = float(os.environ.get("MIN_BUNDLE_PCT", "0"))
DRY_RUN = "--dry-run" in sys.argv
STATS = {"started": int(time.time() * 1000), "creates": 0, "seen": 0, "errors": 0, "bundled": 0, "tech": 0,
         "classifier": "claude" if os.environ.get("ANTHROPIC_API_KEY") else "keywords"}
POOL = ThreadPoolExecutor(16)
seen: set[str] = set()
TASKS: set = set()  # keep references so running tasks are not garbage collected


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


async def run(fn, *a):
    return await asyncio.get_running_loop().run_in_executor(POOL, fn, *a)


def parse_create_event(logs):
    for line in logs:
        if not line.startswith("Program data: "):
            continue
        b = base64.b64decode(line[14:])
        if b[:8] != CREATE_EVENT:
            continue
        o, out = 8, []
        for _ in range(3):
            n = struct.unpack_from("<I", b, o)[0]
            o += 4
            out.append(b[o:o + n].decode("utf-8", "replace"))
            o += n
        return {"name": out[0], "symbol": out[1], "uri": out[2]}
    return None


def get_tx(sig, tries=10):
    for _ in range(tries):
        try:
            t = rpc.tx(sig)
            if t:
                return t
        except Exception:
            pass
        time.sleep(0.5)
    return None


def jito_bundle(sig, tries=8):
    """Returns the Jito bundle containing `sig` (dict) or None."""
    for _ in range(tries):
        try:
            req = urllib.request.Request(f"https://bundles.jito.wtf/api/v1/bundles/transaction/{sig}",
                                         headers={"User-Agent": "Mozilla/5.0"})
            r = json.load(urllib.request.urlopen(req, timeout=10))
            if r and r[0].get("bundle_id"):
                req = urllib.request.Request(f"https://bundles.jito.wtf/api/v1/bundles/bundle/{r[0]['bundle_id']}",
                                             headers={"User-Agent": "Mozilla/5.0"})
                d = json.load(urllib.request.urlopen(req, timeout=10))
                return d[0] if d else None
        except urllib.error.HTTPError as e:
            if e.code not in (404, 429):
                return None
        except Exception:
            pass
        time.sleep(1.5)
    return None


def buy_of(t, mint):
    """(wallet, tokens bought, SOL spent) for a tx, using balance deltas."""
    meta = t["meta"]
    if meta.get("err"):
        return None
    payer = t["transaction"]["message"]["accountKeys"][0]["pubkey"]
    pre = {b["owner"]: float(b["uiTokenAmount"]["uiAmount"] or 0) for b in meta["preTokenBalances"] if b["mint"] == mint}
    post = {b["owner"]: float(b["uiTokenAmount"]["uiAmount"] or 0) for b in meta["postTokenBalances"] if b["mint"] == mint}
    got = post.get(payer, 0) - pre.get(payer, 0)
    if got <= 0:
        return None
    return payer, got, (meta["preBalances"][0] - meta["postBalances"][0]) / 1e9


def has_jito_tip(t):
    for ins in t["transaction"]["message"]["instructions"] + [
            i for g in (t["meta"].get("innerInstructions") or []) for i in g["instructions"]]:
        p = ins.get("parsed")
        if isinstance(p, dict) and p.get("type") == "transfer" and p["info"].get("destination") in JITO_TIP_ACCOUNTS:
            return True
    return False


def analyze_bundle(create_sig, create_tx, mint, creator):
    """Block-0 analysis: Jito bundle contents + every buy that landed in the creation slot."""
    slot = create_tx["slot"]
    res = {"slot": slot, "jito": False, "bundle_txs": 0, "tip_sol": 0.0, "buyers": {}, "dev_tokens": 0.0}
    dev = buy_of(create_tx, mint)
    if dev:
        res["dev_tokens"] = dev[1]
        res["dev_sol"] = dev[2]

    b = jito_bundle(create_sig)
    bundle_sigs = set()
    if b:
        res.update(jito=True, bundle_txs=len(b["txSignatures"]), tip_sol=b.get("landedTipLamports", 0) / 1e9)
        bundle_sigs = set(b["txSignatures"]) - {create_sig}

    # every tx touching the mint in the creation slot (catches multi-bundle / same-block snipes too)
    time.sleep(1.0)
    same_slot = set()
    try:
        for s in rpc.sigs(mint, None, 200):
            if s["slot"] == slot and not s["err"] and s["signature"] != create_sig:
                same_slot.add(s["signature"])
    except Exception:
        pass

    for sig in bundle_sigs | same_slot:
        t = get_tx(sig, 6)
        if not t:
            continue
        r = buy_of(t, mint)
        if not r:
            continue
        w, tok, sol = r
        e = res["buyers"].setdefault(w, {"tokens": 0.0, "sol": 0.0, "in_jito_bundle": False, "tip": False})
        e["tokens"] += tok
        e["sol"] += sol
        e["in_jito_bundle"] |= sig in bundle_sigs
        e["tip"] |= has_jito_tip(t)

    non_dev = {w: e for w, e in res["buyers"].items() if w != creator}
    res["bundle_pct"] = round(100 * sum(e["tokens"] for e in non_dev.values()) / TOTAL_SUPPLY, 2)
    res["bundle_sol"] = round(sum(e["sol"] for e in non_dev.values()), 3)
    res["jito_bundle_pct"] = round(100 * sum(e["tokens"] for e in non_dev.values() if e["in_jito_bundle"]) / TOTAL_SUPPLY, 2)
    res["dev_pct"] = round(100 * res["dev_tokens"] / TOTAL_SUPPLY, 2)
    res["block0_buyers"] = len(non_dev)
    # "bundled" = dev's own Jito bundle carried buys, or several wallets bought in the creation block
    res["bundled"] = bool(res["jito_bundle_pct"] > 0 or len(non_dev) >= 2) and res["bundle_pct"] >= MIN_BUNDLE_PCT
    return res


def post_discord(coin, b, verdict):
    mint = coin["mint"]
    links = [f"[pump.fun](https://pump.fun/coin/{mint})", f"[Axiom](https://axiom.trade/meme/{mint})",
             f"[GMGN](https://gmgn.ai/sol/token/{mint})", f"[Solscan](https://solscan.io/token/{mint})"]
    socials = " · ".join(f"[{k}]({coin[k]})" for k in ("twitter", "website", "telegram") if coin.get(k)) or "none"
    embed = {
        "title": f"{coin['name']} (${coin['symbol']})"[:250],
        "url": f"https://pump.fun/coin/{mint}",
        "color": 0x00C2FF,
        "description": f"**What it is:** {verdict.get('what_it_is', '')}"[:600],
        "fields": [
            {"name": "Tech", "value": f"{verdict['category']} · {verdict.get('built_vs_promised', 'unclear')}"[:1000], "inline": False},
            {"name": "Block-0 bundle", "value": f"**{b['bundle_pct']}%** of supply · {b['block0_buyers']} wallets · {b['bundle_sol']} SOL", "inline": True},
            {"name": "Jito", "value": (f"yes · {b['bundle_txs']} txs · tip {b['tip_sol']} SOL · {b['jito_bundle_pct']}% in bundle" if b["jito"] else "no bundle found"), "inline": True},
            {"name": "Dev buy", "value": f"{b['dev_pct']}% ({round(b.get('dev_sol', 0), 3)} SOL)", "inline": True},
            {"name": "Socials", "value": socials[:1000], "inline": False},
            {"name": "Links", "value": " · ".join(links), "inline": False},
            {"name": "Mint", "value": f"`{mint}`", "inline": False},
        ],
    }
    if DRY_RUN or not WEBHOOK:
        log("ALERT", json.dumps(embed, ensure_ascii=False)[:1500])
        return
    body = json.dumps({"username": "Tech Bundle Bot", "embeds": [embed]}).encode()
    for _ in range(3):
        try:
            urllib.request.urlopen(urllib.request.Request(WEBHOOK, body, {"Content-Type": "application/json",
                                                                          "User-Agent": "Mozilla/5.0"}), timeout=10)
            return
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(2)
                continue
            log("discord error", e.code)
            return


async def handle(sig, logs):
    ev = parse_create_event(logs)
    if not ev:
        return
    t = await run(get_tx, sig)
    if not t:
        return
    keys = [k["pubkey"] for k in t["transaction"]["message"]["accountKeys"]]
    creator = keys[0]
    mint = next((b["mint"] for b in t["meta"]["postTokenBalances"] if b["mint"].endswith("pump")), None) \
        or next((k["pubkey"] for k in t["transaction"]["message"]["accountKeys"][1:] if k.get("signer")), None)
    if not mint:
        return
    b = await run(analyze_bundle, sig, t, mint, creator)
    STATS["seen"] += 1
    tag = "BUNDLED" if b["bundled"] else "clean"
    log(f"{tag:7} {ev['symbol'][:12]:12} {b['bundle_pct']:5}% {b['block0_buyers']}w jito={b['jito']} {mint}")
    if not b["bundled"]:
        return
    STATS["bundled"] += 1
    j = await run(fetch_json, ev["uri"])
    coin = {"mint": mint, "creator": creator, "name": ev["name"], "symbol": ev["symbol"],
            "description": (j.get("description") or "")[:500], "twitter": j.get("twitter"),
            "website": j.get("website"), "telegram": j.get("telegram")}
    verdict = await run(classify, coin)
    log(f"   tech={verdict['is_tech']} ({verdict['method']}: {verdict['reason'][:80]})")
    with open("alerts.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"coin": coin, "bundle": b, "tech": verdict, "ts": time.time()}, ensure_ascii=False) + "\n")
    if verdict["is_tech"]:
        STATS["tech"] += 1
        await run(post_discord, coin, b, verdict)
        if not DRY_RUN:
            await run(web_site.post_alert, coin, b, verdict)


async def safe_handle(sig, logs):
    try:
        await handle(sig, logs)
    except Exception as e:
        STATS["errors"] += 1
        log("error on", sig[:16], type(e).__name__, str(e)[:150].replace(rpc.KEY or "\0", "<key>"))


async def heartbeat():
    """Tells the web UI the bot is alive, with running counts, once a minute."""
    while True:
        log(f"status · creates {STATS['creates']} · analysed {STATS['seen']} · bundled {STATS['bundled']} · "
            f"tech {STATS['tech']} · errors {STATS['errors']} · in flight {len(TASKS)}")
        if not DRY_RUN:
            await run(web_site.post_heartbeat, dict(STATS))
        await asyncio.sleep(60)


async def main():
    log(f"starting · discord={'dry-run' if DRY_RUN or not WEBHOOK else 'on'} · "
        f"classifier={'claude' if os.environ.get('ANTHROPIC_API_KEY') else 'keywords'} · "
        f"site={'on' if web_site.ENABLED and not DRY_RUN else 'off'} · min bundle {MIN_BUNDLE_PCT}%")
    asyncio.create_task(heartbeat())
    while True:
        try:
            async with websockets.connect(WS_URL, ping_interval=20, max_size=None) as ws:
                await ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "logsSubscribe",
                                          "params": [{"mentions": [PUMP_MINT_AUTHORITY]}, {"commitment": "confirmed"}]}))
                log("subscribed to Pump.fun creates")
                async for msg in ws:
                    v = json.loads(msg).get("params", {}).get("result", {}).get("value")
                    if not v or v.get("err") or v["signature"] in seen:
                        continue
                    if len(seen) > 50_000:
                        seen.clear()
                    seen.add(v["signature"])
                    STATS["creates"] += 1
                    t = asyncio.create_task(safe_handle(v["signature"], v["logs"]))
                    TASKS.add(t)
                    t.add_done_callback(TASKS.discard)
        except websockets.exceptions.InvalidStatus as e:
            if e.response.status_code in (401, 403):
                log("Helius rejected the API key (HTTP", e.response.status_code, ") - check HELIUS_API_KEY (.env or Railway variables) "
                    "and your plan/credits on the Helius dashboard. Stopping.")
                return 2
            log("websocket rejected:", e, "- retrying in 10s")
            await asyncio.sleep(10)
        except Exception as e:
            log("websocket dropped:", type(e).__name__, e, "- reconnecting in 3s")
            await asyncio.sleep(3)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
