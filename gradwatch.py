"""Pre-graduation big buys: an old, quiet coin that is already well up its bonding curve suddenly takes one buy
of a large share of supply. Bots tail these straight away (TRAORE, Oct 30: a 6.7% buy took the curve from 66% to
74% after a month of near silence, bots followed within seconds and it graduated 21 minutes later).

Cheap first: every Pump.fun / Raydium LaunchLab trade is decoded from its logs (no RPC call). Only buys that pass
the size and curve checks cost RPC calls (age, quietness, holders, metadata) and one Claude call for the brief.
"""
import base64
import os
import struct
import time

import rpc

TRADE_EVENT = base64.b64decode("vdt/007mYe4=")       # Anchor "TradeEvent", same name on Pump.fun and LaunchLab
PUMP_CURVE_TOKENS = 793_100_000 * 10**6              # tokens a Pump.fun curve sells before it graduates

MIN_BUY_PCT = float(os.environ.get("GRAD_MIN_BUY_PCT", "3"))         # one buy of at least this % of supply
MIN_PROGRESS = float(os.environ.get("GRAD_MIN_PROGRESS", "50"))      # curve at least this % sold after the buy
MIN_AGE_H = float(os.environ.get("GRAD_MIN_AGE_H", "12"))            # coin at least this old
QUIET_MAX = int(os.environ.get("GRAD_QUIET_MAX", "40"))              # at most this many txs in the 24h before
COOLDOWN_H = float(os.environ.get("GRAD_COOLDOWN_H", "6"))           # one alert per coin per this many hours

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_ALERTED: dict[str, float] = {}


def b58(b: bytes) -> str:
    n = int.from_bytes(b, "big")
    s = ""
    while n:
        n, r = divmod(n, 58)
        s = _B58[r] + s
    return "1" * (len(b) - len(b.lstrip(b"\0"))) + s


def _events(logs):
    for line in logs or []:
        if line.startswith("Program data: vdt/007mYe"):
            try:
                d = base64.b64decode(line[14:])
            except ValueError:
                continue
            if d[:8] == TRADE_EVENT:
                yield d[8:]


def decode_pump(logs) -> list[dict]:
    """Pump.fun TradeEvent: mint, sol, tokens, is_buy, user, timestamp, virtual and real reserves."""
    out = []
    for p in _events(logs):
        if len(p) < 200:  # Pump events are ~400 bytes; LaunchLab's 139 (both share the event name)
            continue
        sol, tok = struct.unpack_from("<QQ", p, 32)
        ts, _vs, _vt, _rs, rt = struct.unpack_from("<qQQQQ", p, 81)
        sold = PUMP_CURVE_TOKENS - rt
        out.append({"pad": "pump.fun", "mint": b58(p[:32]), "buy": p[48] == 1, "user": b58(p[49:81]), "ts": ts,
                    "sol": sol / 1e9, "tokens": tok, "progress_after": 100 * sold / PUMP_CURVE_TOKENS,
                    "progress_before": 100 * (sold - tok) / PUMP_CURVE_TOKENS})
    return out


def decode_launchlab(logs) -> list[dict]:
    """Raydium LaunchLab TradeEvent: pool, curve size, virtual reserves, real reserves before/after, amounts,
    fees, then direction (0 = buy). Gives the pool, not the mint: the mint is read from the tx if it qualifies."""
    out = []
    for p in _events(logs):
        if not 32 + 13 * 8 + 1 <= len(p) < 200:
            continue
        u = struct.unpack_from("<13Q", p, 32)
        total_sell, base_before, base_after, amount_out = u[0], u[3], u[5], u[8]
        if not total_sell:
            continue
        out.append({"pad": "raydium", "pool": b58(p[:32]), "buy": p[32 + 104] == 0, "ts": int(time.time()),
                    "tokens": amount_out, "progress_before": 100 * base_before / total_sell,
                    "progress_after": 100 * base_after / total_sell})
    return out


def worth_a_look(ev: dict, supply_raw: int = 10**15) -> bool:
    """Free check on the decoded event alone (supply assumed 1B with 6 decimals, checked again later)."""
    return (ev["buy"] and 100 * ev["tokens"] / supply_raw >= MIN_BUY_PCT
            and MIN_PROGRESS <= ev["progress_after"] < 100)


def cooled(key: str, now: float) -> bool:
    if now - _ALERTED.get(key, 0) < COOLDOWN_H * 3600:
        return False
    _ALERTED[key] = now
    if len(_ALERTED) > 50_000:
        _ALERTED.clear()
    return True


def mint_from_tx(t: dict, tokens: int) -> str | None:
    """LaunchLab: the coin is the mint whose pool vault lost exactly the tokens the buyer got."""
    m = t["meta"]
    pre = {(b["accountIndex"]): int(b["uiTokenAmount"]["amount"]) for b in m.get("preTokenBalances") or []}
    for b in m.get("postTokenBalances") or []:
        drop = pre.get(b["accountIndex"], 0) - int(b["uiTokenAmount"]["amount"])
        if drop > 0 and abs(drop - tokens) <= max(1, tokens // 50):
            return b["mint"]
    return None


def history(mint: str, ts: float) -> dict:
    """Age and quietness from the mint's own signature list (every trade touches the mint)."""
    s = rpc.call("getSignaturesForAddress", [mint, {"limit": 1000}]) or []
    times = [x["blockTime"] for x in s if x.get("blockTime")]
    before = [t for t in times if t < ts - 3]
    quiet = sum(1 for t in before if t >= ts - 86400)
    oldest = min(times) if times else ts
    full = len(s) >= 1000
    age_h = (ts - oldest) / 3600
    return {"quiet_trades": quiet, "age_h": round(age_h, 1), "age_known": not full,
            "old_enough": (age_h >= MIN_AGE_H) or (full and any(t < ts - MIN_AGE_H * 3600 for t in times))}


def holders(mint: str) -> dict:
    """Share of supply in the 10 biggest wallets, the bonding-curve vault left out."""
    sup = rpc.call("getTokenSupply", [mint])["value"]
    supply = int(sup["amount"]) or 1
    try:  # heavy call that public RPCs rate-limit: the alert still goes out without it
        accs = sorted((int(a["amount"]) for a in rpc.call("getTokenLargestAccounts", [mint], retries=3)["value"]), reverse=True)
    except Exception:
        return {"supply": supply, "decimals": sup.get("decimals", 6), "top10_pct": -1, "top1_pct": -1}
    if accs and accs[0] >= 0.2 * supply:  # the curve vault: still holds the unsold part of the curve
        accs = accs[1:]
    top = accs[:10]
    return {"supply": supply, "decimals": sup.get("decimals", 6), "top10_pct": round(100 * sum(top) / supply, 1),
            "top1_pct": round(100 * (top[0] if top else 0) / supply, 1)}


def passes(ev: dict, h: dict) -> str:
    """'' when the coin fits the pattern, else why not (for the log)."""
    if not h["old_enough"]:
        return f"too new ({h['age_h']}h)"
    if h["quiet_trades"] > QUIET_MAX:
        return f"not quiet ({h['quiet_trades']} txs in 24h)"
    return ""


def labels(ev: dict, h: dict, hold: dict) -> dict:
    age_d = h["age_h"] / 24
    return {
        "buy_pct": round(100 * ev["tokens"] / hold["supply"], 2),
        "buy_sol": round(ev.get("sol", 0), 3),
        "progress_before": round(ev["progress_before"], 1), "progress_after": round(ev["progress_after"], 1),
        "age_days": round(age_d, 1), "age_known": h["age_known"], "quiet_trades": h["quiet_trades"],
        "top10_pct": hold["top10_pct"], "buyer": ev.get("user", ""),
    }
