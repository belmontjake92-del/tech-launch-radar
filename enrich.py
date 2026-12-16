"""Enrich every bought coin with pump.fun data (socials, creation time, ATH) + on-chain metadata fallback."""
import json,os,time,urllib.request
from concurrent.futures import ThreadPoolExecutor
from meta import assets, enrich as onchain
buys=json.load(open("buys.json"))
cache=json.load(open("enriched.json",encoding="utf-8")) if os.path.exists("enriched.json") else {}
def pump(m):
    for i in range(4):
        try:
            req=urllib.request.Request(f"https://frontend-api-v3.pump.fun/coins-v2/{m}",headers={"User-Agent":"Mozilla/5.0","Accept":"application/json"})
            return json.load(urllib.request.urlopen(req,timeout=15))
        except urllib.error.HTTPError as e:
            if e.code==404: return None
            time.sleep(2*(i+1))
        except Exception: time.sleep(2*(i+1))
    return None
todo=[m for m in buys if m not in cache]
print("to enrich",len(todo),flush=True)
def one(m):
    p=pump(m) or {}
    by=buys[m]; f=min(by.values(),key=lambda x:x["slot"])
    r=dict(mint=m,name=p.get("name"),symbol=p.get("symbol"),description=(p.get("description") or "")[:500],
           twitter=p.get("twitter"),website=p.get("website"),telegram=p.get("telegram"),creator=p.get("creator"),
           created=(p.get("created_timestamp") or 0)//1000 or None,ath_mcap_usd=p.get("ath_market_cap"),graduated=p.get("complete"),
           first_buy_time=f["time"],buy_sol=f["sol"],entry_mcap_sol=round(f["sol"]/f["tok"]*1e9,1) if f["tok"] else None,
           wallets=len(by),source=f["source"],from_pump=bool(p))
    r["delay_sec"]=(r["first_buy_time"]-r["created"]) if r["created"] else None
    return m,r
done=0
with ThreadPoolExecutor(5) as ex:
    for m,r in ex.map(one,todo):
        cache[m]=r; done+=1
        if done%100==0:
            json.dump(cache,open("enriched.json","w",encoding="utf-8"),ensure_ascii=False); print("enriched",done,flush=True)
# on-chain fallback for coins pump.fun didn't know
miss=[m for m,r in cache.items() if not r["name"]]
if miss:
    for a in assets(miss):
        if not a: continue
        o=onchain(a); r=cache[a["id"]]
        for k in ("name","symbol","description","twitter","website","telegram"): r[k]=r[k] or o.get(k)
json.dump(cache,open("enriched.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
print("saved",len(cache),"pump-known",sum(r["from_pump"] for r in cache.values()),flush=True)
