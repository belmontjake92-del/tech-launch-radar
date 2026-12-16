import json,os
from concurrent.futures import ThreadPoolExecutor
from rpc import sigs
E=json.load(open("enriched.json",encoding="utf-8")); buys=json.load(open("buys.json"))
def one(m):
    f=min(buys[m].values(),key=lambda x:x["slot"]); b=f["sig"]; n=0
    for i in range(15):
        try: s=sigs(m,b)
        except Exception: return m,None,None,n
        if not s: return m,f["slot"],f["time"],n   # first buy was the earliest tx
        n+=len(s); b=s[-1]["signature"]
        if len(s)<1000: return m,s[-1]["slot"],s[-1]["blockTime"],n
    return m,None,None,n
todo=[m for m,e in E.items() if e.get("created") is None]
with ThreadPoolExecutor(8) as ex:
    for i,(m,slot,t,n) in enumerate(ex.map(one,todo)):
        e=E[m]; e["create_slot"]=slot; e["created"]=t; e["txs_before"]=n
        f=min(buys[m].values(),key=lambda x:x["slot"])
        e["delay_slots"]=(f["slot"]-slot) if slot else None
        e["delay_sec"]=(f["time"]-t) if t else None
        if i%200==0: print(i,flush=True); json.dump(E,open("enriched.json","w",encoding="utf-8"),ensure_ascii=False)
json.dump(E,open("enriched.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
print("done",sum(e["created"] is not None for e in E.values()))
