"""Live launch watcher for Pump.fun, Raydium LaunchLab and Meteora DBC: early-buy patterns + tech filter + Claude grade.

Run:  python bundlebot.py            (live)
      python bundlebot.py --dry-run  (print alerts instead of posting to Discord)
.env: HELIUS_API_KEY, DISCORD_WEBHOOK_URL, optional ANTHROPIC_API_KEY, MIN_BUNDLE_PCT (default 0)
"""
import asyncio
import base64
import json
import re
import os
import struct
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import websockets

import rpc
from meta import fetch_json, image_url
from tech import classify, prefilter, series_stem
import webui as web_site

PUMP_MINT_AUTHORITY = "TSLvdd1pWpHVjahSpsvCXUbgwsL3JAcvokwaKt1eokM"  # signs every Pump.fun create, no trades
CREATE_EVENT = bytes.fromhex("1b72a94ddeeb6376")
RAYDIUM_LAUNCHLAB = "LanMV9sAd7wArD4vJFi2qDdfnVhFxYSUg6eADduJ3uj"  # Raydium LaunchLab (Bonk.fun and others)
METEORA_DBC = "dbcij3LWUppWqq96dh6gJWwBifmcGfLSB5D4DuSMaqN"        # Meteora Dynamic Bonding Curve (Bags, Believe and others)
# launchpad -> address to watch; Pump.fun is watched through its mint authority, which only signs creates
LAUNCHPADS = {"pump.fun": PUMP_MINT_AUTHORITY, "raydium": RAYDIUM_LAUNCHLAB, "meteora": METEORA_DBC}
# Raydium and Meteora programs also carry every trade, so a create is recognised by its instruction name
CREATE_IX = {
    RAYDIUM_LAUNCHLAB: {"Initialize", "InitializeV2", "InitializeWithToken2022"},
    METEORA_DBC: {"InitializeVirtualPoolWithSplToken", "InitializeVirtualPoolWithToken2022"},
}
QUOTE_MINTS = {"So11111111111111111111111111111111111111112", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
               "USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB"}
_INVOKE = re.compile(r"^Program (\w+) invoke \[\d+\]$")
_DONE = re.compile(r"^Program (\w+) (?:success|failed)")
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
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
# Discord gets only launches with an early-buy pattern unless this is set; the site gets every tech launch
ALERT_CLEAN_DISCORD = os.environ.get("ALERT_CLEAN_DISCORD", "") == "1"
# Clean launches (no early-buy pattern) are skipped unless this is set
INCLUDE_CLEAN = os.environ.get("INCLUDE_CLEAN", "") == "1"
# ...but a clean launch with real project signals still goes to Claude, and is kept only if graded high-end
CLEAN_MIN_QUALITY = int(os.environ.get("CLEAN_MIN_QUALITY", "3"))
# grades a clean launch needs to be kept ("high-end" only was too strict: real early products grade "solid")
CLEAN_GRADES = set(os.environ.get("CLEAN_GRADES", "high-end,solid").split(","))
NAMES_SEEN: dict[str, float] = {}  # name/ticker -> first seen; repeats within a day are copy launches
DRY_RUN = "--dry-run" in sys.argv
STATS = {"started": int(time.time() * 1000), "creates": 0, "seen": 0, "errors": 0, "candidates": 0, "claude_calls": 0, "bundled": 0, "tech": 0,
         "classifier": "claude" if os.environ.get("ANTHROPIC_API_KEY") else "keywords",
         "creates_by_launchpad": {p: 0 for p in LAUNCHPADS}, "by_launchpad": {}}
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


def is_create(program, logs):
    """True if `program` itself ran one of its create instructions (not a trade, not another program's 'Initialize')."""
    stack = []
    for line in logs or []:
        m = _INVOKE.match(line)
        if m:
            stack.append(m.group(1))
        elif _DONE.match(line):
            if stack:
                stack.pop()
        elif stack and stack[-1] == program and line.startswith("Program log: Instruction: ") \
                and line[26:].strip() in CREATE_IX[program]:
            return True
    return False


def _b58decode(s):
    n = 0
    for ch in s:
        n = n * 58 + B58.index(ch)
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return b"\0" * (len(s) - len(s.lstrip("1"))) + b


def _three_strings(b, o):
    out = []
    for _ in range(3):
        if o + 4 > len(b):
            return None
        n = struct.unpack_from("<I", b, o)[0]
        o += 4
        if n > 400 or o + n > len(b):
            return None
        out.append(b[o:o + n].decode("utf-8", "replace"))
        o += n
    return out


def launch_meta(t, program):
    """Name, ticker, metadata URI and mint of a Raydium LaunchLab / Meteora DBC create, read from the instruction itself.
    Both take (name, symbol, uri) as their first string arguments: Meteora right after the 8-byte discriminator,
    LaunchLab after the discriminator and a 1-byte decimals field."""
    ixs = list(t["transaction"]["message"]["instructions"]) + [
        i for g in (t["meta"].get("innerInstructions") or []) for i in g["instructions"]]
    held = {}
    for bal in t["meta"].get("postTokenBalances") or []:
        if bal["mint"] not in QUOTE_MINTS:
            held[bal["mint"]] = held.get(bal["mint"], 0.0) + float(bal["uiTokenAmount"]["uiAmount"] or 0)
    for ins in ixs:
        if ins.get("programId") != program or not ins.get("data"):
            continue
        try:
            b = _b58decode(ins["data"])
        except ValueError:
            continue
        for off in (8, 9):
            s = _three_strings(b, off)
            if s and s[0] and re.match(r"^(?:https?://|ipfs://|ar://)", s[2]):
                accts = ins.get("accounts") or []
                mint = next((a for a in accts if a in held), None) or (max(held, key=held.get) if held else None)
                if mint:
                    return {"name": s[0], "symbol": s[1], "uri": s[2], "mint": mint, "supply": held.get(mint) or TOTAL_SUPPLY}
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


EARLY_SLOTS = 5          # "early" = creation block plus the next 5 (about 2 seconds)
SOLO_BLOCK0_PCT = float(os.environ.get("SOLO_BLOCK0_PCT", "5"))  # one wallet taking this much in block 0 = bundle
INSTANT_GRAD_PCT = 75    # dev buy that takes (nearly) the whole bonding curve: the coin graduates at once
BIG_DEV_PCT = 20         # dev buys are exempt from the block-0 fee, so bundlers load the dev wallet instead
CLUSTER_WALLETS, CLUSTER_PCT = 3, 5.0
LAUNCH_TYPES = ["instant graduation", "block-0 bundle", "early cluster", "big dev buy", "clean"]


def launch_labels(r):
    """Every label that applies, most telling first. 'clean' only when nothing else does."""
    labels = []
    if r["dev_pct"] >= INSTANT_GRAD_PCT:
        labels.append("instant graduation")
    if r["jito_bundle_pct"] > 0 or r["block0_buyers"] >= 2 or (r["block0_buyers"] == 1 and r["bundle_pct"] >= SOLO_BLOCK0_PCT):
        labels.append("block-0 bundle")
    elif r["early_buyers"] >= CLUSTER_WALLETS and r["early_pct"] >= CLUSTER_PCT:
        labels.append("early cluster")
    if BIG_DEV_PCT <= r["dev_pct"] < INSTANT_GRAD_PCT:
        labels.append("big dev buy")
    return labels or ["clean"]


def analyze_bundle(create_sig, create_tx, mint, creator, supply=TOTAL_SUPPLY):
    """Early-buy analysis: dev buy, Jito bundle, and every buy in the creation block and the next EARLY_SLOTS blocks."""
    slot = create_tx["slot"]
    res = {"slot": slot, "jito": False, "bundle_txs": 0, "tip_sol": 0.0, "buyers": {}, "dev_tokens": 0.0, "dev_sol": 0.0}
    dev = buy_of(create_tx, mint)
    if dev:
        res["dev_tokens"] = dev[1]
        res["dev_sol"] = dev[2]

    # A bundle needs a tip somewhere; if the create tx carries none, look it up briefly instead of retrying for ~12s.
    b = jito_bundle(create_sig, 8 if has_jito_tip(create_tx) else 2)
    bundle_sigs = set()
    if b:
        res.update(jito=True, bundle_txs=len(b["txSignatures"]), tip_sol=b.get("landedTipLamports", 0) / 1e9)
        bundle_sigs = set(b["txSignatures"]) - {create_sig}

    # wait until the early window has landed (~0.4s a block), then read every tx on the mint in it
    time.sleep(2.5)
    offsets = {}
    try:
        for s in rpc.sigs(mint, None, 300):
            d = s["slot"] - slot
            if 0 <= d <= EARLY_SLOTS and not s["err"] and s["signature"] != create_sig:
                offsets[s["signature"]] = d
    except Exception:
        pass
    for sig in bundle_sigs:
        offsets.setdefault(sig, 0)

    for sig, d in offsets.items():
        t = get_tx(sig, 6)
        if not t:
            continue
        r = buy_of(t, mint)
        if not r:
            continue
        w, tok, sol = r
        e = res["buyers"].setdefault(w, {"tokens": 0.0, "sol": 0.0, "first_slot": d, "in_jito_bundle": False, "tip": False})
        e["tokens"] += tok
        e["sol"] += sol
        e["first_slot"] = min(e["first_slot"], d)
        e["in_jito_bundle"] |= sig in bundle_sigs
        e["tip"] |= has_jito_tip(t)

    others = {w: e for w, e in res["buyers"].items() if w != creator}
    block0 = {w: e for w, e in others.items() if e["first_slot"] == 0}
    pct = lambda es: round(100 * sum(e["tokens"] for e in es) / supply, 2)
    res["bundle_pct"] = pct(block0.values())
    res["bundle_sol"] = round(sum(e["sol"] for e in block0.values()), 3)
    res["block0_buyers"] = len(block0)
    res["jito_bundle_pct"] = pct(e for e in others.values() if e["in_jito_bundle"])
    res["early_buyers"] = len(others)
    res["early_pct"] = pct(others.values())
    res["early_sol"] = round(sum(e["sol"] for e in others.values()), 3)
    res["dev_pct"] = round(100 * res["dev_tokens"] / supply, 2)
    res["dev_sol"] = round(res["dev_sol"], 3)
    res["labels"] = launch_labels(res)
    res["launch_type"] = res["labels"][0]
    res["bundled"] = res["launch_type"] != "clean"
    return res


def post_discord(coin, b, verdict):
    mint = coin["mint"]
    pl = platform_link(coin.get("launchpad", "pump.fun"), mint)
    links = [f"[{pl[0]}]({pl[1]})", f"[Axiom](https://axiom.trade/meme/{mint})",
             f"[GMGN](https://gmgn.ai/sol/token/{mint})", f"[Solscan](https://solscan.io/token/{mint})"]
    socials = " · ".join(f"[{k}]({coin[k]})" for k in ("twitter", "website", "telegram") if coin.get(k)) or "none"
    embed = {
        "title": f"{coin['name']} (${coin['symbol']})"[:250],
        "url": f"https://pump.fun/coin/{mint}",
        "color": {"instant graduation": 0x2ECC71, "block-0 bundle": 0xE67E22, "early cluster": 0xF1C40F, "big dev buy": 0xE74C3C}.get(b["launch_type"], 0x00C2FF),
        "description": f"**What it is:** {verdict.get('what_it_is', '')}"[:600],
        "fields": [
            {"name": "Tech", "value": f"**{verdict.get('grade', 'unrated')}** · {verdict['category']} · {verdict.get('built_vs_promised', 'unclear')}"[:1000], "inline": False},
            {"name": "Red flags", "value": (", ".join(verdict.get("red_flags") or []) or "none")[:1000], "inline": False},
            {"name": "Launch type", "value": f"{coin.get('launchpad', 'pump.fun')} · " + " · ".join(b["labels"]), "inline": False},
            {"name": "Dev buy", "value": f"**{b['dev_pct']}%** ({b['dev_sol']} SOL)", "inline": True},
            {"name": "Block 0", "value": f"{b['bundle_pct']}% · {b['block0_buyers']} wallets · {b['bundle_sol']} SOL", "inline": True},
            {"name": f"Blocks 0-{EARLY_SLOTS}", "value": f"{b['early_pct']}% · {b['early_buyers']} wallets · {b['early_sol']} SOL", "inline": True},
            {"name": "Jito", "value": (f"yes · {b['bundle_txs']} txs · tip {b['tip_sol']} SOL · {b['jito_bundle_pct']}% in bundle" if b["jito"] else "no bundle found"), "inline": False},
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


def platform_link(pad, mint):
    return {"pump.fun": ("pump.fun", f"https://pump.fun/coin/{mint}"),
            "raydium": ("Raydium", f"https://raydium.io/launchpad/token/?mint={mint}"),
            "meteora": ("Jupiter", f"https://jup.ag/tokens/{mint}")}.get(pad, ("DexScreener", f"https://dexscreener.com/solana/{mint}"))


SERIES_SEEN: dict[str, dict[str, float]] = {}    # ticker stem -> {ticker: first seen}
CREATORS_SEEN: dict[str, dict[str, float]] = {}  # launching wallet -> {mint: first seen}
SERIES_MIN = int(os.environ.get("SERIES_MIN", "3"))      # 3rd numbered coin of one stem in a day = spam series
CREATOR_MAX = int(os.environ.get("CREATOR_MAX", "3"))    # a wallet's 3rd launch in a day = serial launcher


def spam_family(mint: str, symbol: str, creator: str, pad: str, now: float) -> str:
    """Reason text if this coin is part of a spam family seen in the last 24h, else ''. Remembers the coin.
    Serial-launcher check is Pump.fun only: elsewhere the paying wallet can be the platform's."""
    reasons = []
    stem = series_stem(symbol)
    if stem:
        seen = {k: t for k, t in SERIES_SEEN.get(stem, {}).items() if now - t < 86400}
        seen.setdefault(str(symbol).upper(), now)
        SERIES_SEEN[stem] = seen
        if len(seen) >= SERIES_MIN:
            reasons.append(f"numbered series {stem}* ({len(seen)} today)")
    if creator and pad == "pump.fun":
        seen = {k: t for k, t in CREATORS_SEEN.get(creator, {}).items() if now - t < 86400}
        seen.setdefault(mint, now)
        CREATORS_SEEN[creator] = seen
        if len(seen) >= CREATOR_MAX:
            reasons.append(f"wallet launched {len(seen)} coins today")
    for d in (SERIES_SEEN, CREATORS_SEEN):
        if len(d) > 200_000:
            d.clear()
    return "; ".join(reasons)


async def handle(sig, logs, pad="pump.fun"):
    ev = parse_create_event(logs) if pad == "pump.fun" else None
    if pad == "pump.fun" and not ev:
        return
    t = await run(get_tx, sig)
    if not t:
        return
    keys = [k["pubkey"] for k in t["transaction"]["message"]["accountKeys"]]
    creator = keys[0]
    supply = TOTAL_SUPPLY
    if pad == "pump.fun":
        mint = next((b["mint"] for b in t["meta"]["postTokenBalances"] if b["mint"].endswith("pump")), None) \
            or next((k["pubkey"] for k in t["transaction"]["message"]["accountKeys"][1:] if k.get("signer")), None)
    else:
        ev = launch_meta(t, LAUNCHPADS[pad])
        if not ev:
            log(f"{pad} create not decoded", sig[:20])
            return
        mint, supply = ev["mint"], ev["supply"]
    if not mint:
        return
    # early-buy analysis waits for the next few blocks; fetch the coin's metadata at the same time
    b, j = await asyncio.gather(run(analyze_bundle, sig, t, mint, creator, supply), run(fetch_json, ev["uri"]))
    j = j if isinstance(j, dict) else {}
    STATS["seen"] += 1
    if b["bundled"]:
        STATS["bundled"] += 1
    log(f"{pad[:7]:7} {b['launch_type'][:12]:12} {ev['symbol'][:12]:12} dev {b['dev_pct']:5}% · b0 {b['bundle_pct']:5}% {b['block0_buyers']}w"
        f" · 0-{EARLY_SLOTS} {b['early_pct']:5}% {b['early_buyers']}w · jito={b['jito']} {mint}")
    coin = {"mint": mint, "creator": creator, "name": ev["name"], "symbol": ev["symbol"], "launchpad": pad,
            "description": (j.get("description") or "")[:500], "twitter": j.get("twitter"),
            "website": j.get("website"), "telegram": j.get("telegram"), "image": image_url(j.get("image"))}
    # copy launches: the same name or ticker again within a day
    now = time.time()
    # spam families: numbered series (SNOWBALL61, SNOWBALL62...) and wallets that launch coin after coin
    # (CLANKERPAD bots...). Every launch is counted; the coin is dropped below, before any AI call.
    spam = spam_family(mint, ev["symbol"], creator, pad, now)
    k = re.sub(r"[^a-z0-9]", "", ev["name"].lower())
    copy = bool(k) and now - NAMES_SEEN.get(k, 0) < 86400
    if k and not copy:
        NAMES_SEEN[k] = now
    if len(NAMES_SEEN) > 200_000:
        NAMES_SEEN.clear()
    if copy:
        return
    clean = not b["bundled"]
    if not clean and b["bundle_pct"] < MIN_BUNDLE_PCT:
        return
    ok, hits, q = await run(prefilter, coin)
    if not ok:
        return
    if spam:
        STATS["spam"] = STATS.get("spam", 0) + 1
        log(f"   spam {pad} {ev['symbol'][:12]}: {spam}")
        return
    # clean launches only reach Claude with strong project signals, and are kept only if graded high-end
    strict_clean = clean and not INCLUDE_CLEAN
    if strict_clean and q["score"] < CLEAN_MIN_QUALITY:
        return
    STATS["candidates"] += 1
    if os.environ.get("ANTHROPIC_API_KEY"):
        STATS["claude_calls"] += 1
    verdict = await run(classify, coin)
    log(f"   candidate {pad} {'clean ' if clean else ''}{ev['symbol'][:12]} -> {verdict.get('grade')} ({verdict['method']}): {verdict['reason'][:90]}")
    if not verdict["is_tech"]:
        return
    if strict_clean and verdict.get("grade") not in CLEAN_GRADES:
        return
    # serious red flags (impersonation, launched off someone else's tweet or repo, third-party deployer, dead or
    # copied product, honeypot): not shown anywhere
    if verdict.get("serious_flags"):
        log(f"   dropped {ev['symbol'][:12]}: serious red flags: {'; '.join(verdict['serious_flags'])[:120]}")
        return
    STATS["tech"] += 1
    STATS["by_launchpad"][pad] = STATS["by_launchpad"].get(pad, 0) + 1
    with open("alerts.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"coin": coin, "bundle": b, "tech": verdict, "ts": time.time()}, ensure_ascii=False) + "\n")
    if b["bundled"] or ALERT_CLEAN_DISCORD or verdict.get("grade") == "high-end":
        await run(post_discord, coin, b, verdict)
    if not DRY_RUN:
        await run(web_site.post_alert, coin, b, verdict)


async def safe_handle(sig, logs, pad="pump.fun"):
    try:
        await handle(sig, logs, pad)
    except Exception as e:
        STATS["errors"] += 1
        log("error on", sig[:16], type(e).__name__, str(e)[:150].replace(rpc.KEY or "\0", "<key>"))


async def heartbeat():
    """Tells the web UI the bot is alive, with running counts, once a minute."""
    while True:
        by = " ".join(f"{k} {v}" for k, v in STATS["creates_by_launchpad"].items())
        log(f"status · creates {STATS['creates']} ({by}) · analysed {STATS['seen']} · pattern {STATS['bundled']} · "
            f"spam skipped {STATS.get('spam', 0)} · candidates {STATS['candidates']} · claude {STATS['claude_calls']} · "
            f"tech {STATS['tech']} · errors {STATS['errors']} · in flight {len(TASKS)}")
        if not DRY_RUN:
            await run(web_site.post_heartbeat, dict(STATS))
        await asyncio.sleep(60)


async def listen(pad):
    """One websocket per launchpad. Pump.fun's feed is creates only; Raydium/Meteora feeds carry trades too,
    so their creates are picked out by instruction name before any RPC call is made."""
    address = LAUNCHPADS[pad]
    while True:
        try:
            async with websockets.connect(WS_URL, ping_interval=20, max_size=None) as ws:
                await ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "logsSubscribe",
                                          "params": [{"mentions": [address]}, {"commitment": "confirmed"}]}))
                log(f"subscribed to {pad} creates")
                async for msg in ws:
                    v = json.loads(msg).get("params", {}).get("result", {}).get("value")
                    if not v or v.get("err") or v["signature"] in seen:
                        continue
                    if pad != "pump.fun" and not is_create(address, v.get("logs")):
                        continue
                    if len(seen) > 50_000:
                        seen.clear()
                    seen.add(v["signature"])
                    STATS["creates"] += 1
                    STATS["creates_by_launchpad"][pad] += 1
                    t = asyncio.create_task(safe_handle(v["signature"], v["logs"], pad))
                    TASKS.add(t)
                    t.add_done_callback(TASKS.discard)
                log(f"{pad} websocket closed by server (code {ws.close_code}, {ws.close_reason or 'no reason'}) - reconnecting")
        except websockets.exceptions.InvalidStatus as e:
            if e.response.status_code in (401, 403):
                log("Helius rejected the API key (HTTP", e.response.status_code, ") - check HELIUS_API_KEY (.env or Railway variables) "
                    "and your plan/credits on the Helius dashboard. Stopping.")
                return 2
            log(f"{pad} websocket rejected:", e, "- retrying in 10s")
            await asyncio.sleep(10)
        except Exception as e:
            log(f"{pad} websocket dropped:", type(e).__name__, e, "- reconnecting in 3s")
            await asyncio.sleep(3)


async def main():
    pads = [p.strip() for p in os.environ.get("LAUNCHPADS", ",".join(LAUNCHPADS)).split(",") if p.strip() in LAUNCHPADS]
    log(f"starting · launchpads={','.join(pads)} · discord={'dry-run' if DRY_RUN or not WEBHOOK else 'on'} · "
        f"classifier={'claude' if os.environ.get('ANTHROPIC_API_KEY') else 'keywords'} · "
        f"site={'on' if web_site.ENABLED and not DRY_RUN else 'off'} · min bundle {MIN_BUNDLE_PCT}% · "
        f"clean launches: {'all' if INCLUDE_CLEAN else f'quality >= {CLEAN_MIN_QUALITY} and high-end only'}")
    asyncio.create_task(heartbeat())
    done, _ = await asyncio.wait([asyncio.create_task(listen(p)) for p in pads], return_when=asyncio.FIRST_COMPLETED)
    return next(iter(done)).result()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
