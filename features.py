"""Build a labeled dataset: what did a launch look like right BEFORE the fleet bought it, vs random launches.

positives = Pump.fun coins the fleet bought within 60s of launch (in the window)
negatives = random Pump.fun launches in the same window that the fleet never bought,
            snapshotted at a delay drawn from the positives' delay distribution
"""
import json
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from bundlebot import jito_bundle
from meta import assets, enrich as onchain_meta
from rpc import call, sigs

FLEET = {"DA1dom2yTnLbRzsR2tBUFnQXnZv5vKgEAG4ze6SEthcU", "9HtipyWJ1dwPzeNfyvfoQqQ76zMJGy4FHnfryxeuk6f1",
         "EQbb6kdVFPTKbXxt49wdzkAas1ewHzFk7ibRjQfuQPPs"}
PUMP_MA = "TSLvdd1pWpHVjahSpsvCXUbgwsL3JAcvokwaKt1eokM"
WSOL = "So11111111111111111111111111111111111111112"
START = int(time.mktime(time.strptime("2026-09-28", "%Y-%m-%d"))) - time.timezone
END = START + 4 * 86400
N_NEG = int(sys.argv[1]) if len(sys.argv) > 1 else 1500

TOOLS = {"usepaid": r"usepaid", "j7tracker": r"j7tracker", "stonkfun": r"stonkfun", "rapidlaunch": r"rapidlaunch",
         "uxento": r"uxento", "clawpump": r"clawpump", "hyped": r"via hyped", "froink": r"froink",
         "fees_to": r"fees? (?:go(?:es)? )?to @", "usefunded": r"usefunded", "bags": r"\bbags\b"}


def history(mint, until_ts, cap_pages=15):
    out, token = [], None
    for _ in range(cap_pages):
        opts = {"transactionDetails": "full", "sortOrder": "asc", "limit": 100, "encoding": "jsonParsed",
                "maxSupportedTransactionVersion": 1, "filters": {"blockTime": {"lte": until_ts}}}
        if token:
            opts["paginationToken"] = token
        r = call("getTransactionsForAddress", [mint, opts])
        out += r.get("data") or []
        token = r.get("paginationToken")
        if not token:
            return out, False
    return out, True  # truncated


def tx_features(mint, txs, create_ts):
    if not txs:
        return None
    c = txs[0]
    keys = [k["pubkey"] for k in c["transaction"]["message"]["accountKeys"]]
    if PUMP_MA not in keys:
        return None
    creator, curve = keys[0], keys[2]
    slot0 = c["slot"]
    buyers, sellers, b0 = {}, set(), {}
    n_buy = n_sell = 0
    sol_in = sol_out = 0.0
    curve_sol = 0.0
    dev_tokens = 0.0
    n_failed = 0
    for t in txs:
        m = t["meta"]
        if m.get("err"):
            n_failed += 1
            continue
        ks = [k["pubkey"] for k in t["transaction"]["message"]["accountKeys"]]
        if curve in ks:
            curve_sol = m["postBalances"][ks.index(curve)] / 1e9
        payer = ks[0]
        pre = sum(float(b["uiTokenAmount"]["uiAmount"] or 0) for b in m["preTokenBalances"] if b["mint"] == mint and b.get("owner") == payer)
        post = sum(float(b["uiTokenAmount"]["uiAmount"] or 0) for b in m["postTokenBalances"] if b["mint"] == mint and b.get("owner") == payer)
        d = post - pre
        sol = (m["preBalances"][0] - m["postBalances"][0]) / 1e9
        if d > 0:
            n_buy += 1
            sol_in += max(sol, 0)
            if payer == creator:
                dev_tokens += d
            else:
                buyers[payer] = buyers.get(payer, 0) + d
                if t["slot"] == slot0:
                    b0[payer] = b0.get(payer, 0) + d
        elif d < 0:
            n_sell += 1
            sellers.add(payer)
            sol_out += max(-sol, 0)
    top = sorted(buyers.values(), reverse=True)
    last = txs[-1]["blockTime"]
    return {
        "creator": creator, "create_sig": c["transaction"]["signatures"][0], "n_tx": len(txs), "n_failed": n_failed, "fail_ratio": round(n_failed / len(txs), 3), "n_buy": n_buy,
        "n_sell": n_sell, "uniq_buyers": len(buyers), "uniq_sellers": len(sellers), "sol_in": round(sol_in, 3),
        "sol_out": round(sol_out, 3), "curve_sol": round(curve_sol, 3), "dev_pct": round(dev_tokens / 1e7, 2),
        "block0_buyers": len(b0), "block0_pct": round(sum(b0.values()) / 1e7, 2),
        "top1_pct": round(top[0] / 1e7, 2) if top else 0, "top5_pct": round(sum(top[:5]) / 1e7, 2),
        "tx_per_sec": round(len(txs) / max(1, last - create_ts + 1), 2),
    }


def meta_features(md):
    desc = (md.get("description") or "").lower()
    tw = md.get("twitter") or ""
    f = {"has_twitter": bool(tw), "twitter_is_tweet": "/status/" in tw, "twitter_is_community": "/communities/" in tw,
         "has_website": bool(md.get("website")), "has_telegram": bool(md.get("telegram")), "desc_len": len(desc),
         "name": md.get("name"), "symbol": md.get("symbol"), "description": (md.get("description") or "")[:300],
         "twitter": tw, "website": md.get("website")}
    for k, rx in TOOLS.items():
        f["tool_" + k] = bool(re.search(rx, desc))
    return f


def one(job):
    mint, create_ts, snap_ts, label, md = job
    try:
        txs, trunc = history(mint, snap_ts)
        # never let the fleet's own trades leak into the features
        txs = [t for t in txs if t["transaction"]["message"]["accountKeys"][0]["pubkey"] not in FLEET]
        f = tx_features(mint, txs, create_ts)
        if not f:
            return None
        b = jito_bundle(f["create_sig"], 2)
        f["jito_bundle_txs"] = len(b["txSignatures"]) if b else 0
        f.update(meta_features(md), mint=mint, label=label, delay=snap_ts - create_ts, truncated=trunc)
        return f
    except Exception as e:
        return None


def negatives(exclude, n):
    pool, before = [], None
    while True:
        s = sigs(PUMP_MA, before)
        if not s:
            break
        before = s[-1]["signature"]
        pool += [x for x in s if not x["err"] and START <= (x["blockTime"] or 0) < END]
        if (s[-1]["blockTime"] or 0) < START:
            break
    print("creates in window:", len(pool), flush=True)
    random.seed(7)
    random.shuffle(pool)
    out = []
    with ThreadPoolExecutor(8) as ex:
        for x in pool[: n * 2]:
            out.append(x)
    def mint_of(x):
        try:
            t = call("getTransaction", [x["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1}])
            return next((b["mint"] for b in t["meta"]["postTokenBalances"] if b["mint"] != WSOL), None), x["blockTime"]
        except Exception:
            return None, None
    with ThreadPoolExecutor(8) as ex:
        res = [(m, ts) for m, ts in ex.map(mint_of, out) if m and m not in exclude]
    return res[:n], len(pool)


if __name__ == "__main__":
    buys = json.load(open("buys.json"))
    if os.path.exists("jobs.json"):
        J = json.load(open("jobs.json", encoding="utf-8"))
        jobs, pool_size = [tuple(j) for j in J["jobs"]], J["pool"]
    else:
        early = [e for e in json.load(open("early.json", encoding="utf-8")) if START <= e["created"] < END]
        delays = [max(1, e["delay_sec"]) for e in early]
        jobs = []
        for e in early:
            f = min(buys[e["mint"]].values(), key=lambda x: x["slot"])
            jobs.append((e["mint"], e["created"], f["time"] - 1, 1, e))
        negs, pool_size = negatives(set(buys), N_NEG)
        random.seed(11)
        md = {a["id"]: a for a in assets([m for m, _ in negs]) if a}
        with ThreadPoolExecutor(10) as ex:
            metas = dict(zip([m for m, _ in negs], ex.map(lambda m: onchain_meta(md[m]) if m in md else {}, [m for m, _ in negs])))
        for m, ts in negs:
            jobs.append((m, ts, ts + random.choice(delays), 0, metas.get(m, {})))
        json.dump({"jobs": jobs, "pool": pool_size}, open("jobs.json", "w", encoding="utf-8"), ensure_ascii=False)
    done = set()
    if os.path.exists("dataset.jsonl"):
        done = {json.loads(l)["mint"] for l in open("dataset.jsonl", encoding="utf-8")}
    if os.path.exists("dataset_skipped.txt"):
        done |= set(open("dataset_skipped.txt").read().split())
    todo = [j for j in jobs if j[0] not in done]
    print("jobs", len(jobs), "todo", len(todo), flush=True)
    with ThreadPoolExecutor(8) as ex, open("dataset.jsonl", "a", encoding="utf-8") as out, open("dataset_skipped.txt", "a") as skip:
        for i, (j, r) in enumerate(zip(todo, ex.map(one, todo))):
            if r:
                out.write(json.dumps(r, ensure_ascii=False) + "\n"); out.flush()
            else:
                skip.write(j[0] + "\n"); skip.flush()
            if i % 100 == 0:
                print("featurized", i, flush=True)
    rows = [json.loads(l) for l in open("dataset.jsonl", encoding="utf-8")]
    json.dump({"rows": rows, "creates_in_window": pool_size}, open("dataset.json", "w", encoding="utf-8"), ensure_ascii=False)
    print("saved", len(rows), "pos", sum(r["label"] for r in rows), flush=True)
