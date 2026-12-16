"""Find every coin the fleet wallets bought, when (vs creation), and entry mcap. Fast: Helius parsed history."""
import json,sys,time,urllib.request
from concurrent.futures import ThreadPoolExecutor
import rpc
from rpc import sigs
W=["DA1dom2yTnLbRzsR2tBUFnQXnZv5vKgEAG4ze6SEthcU","9HtipyWJ1dwPzeNfyvfoQqQ76zMJGy4FHnfryxeuk6f1","EQbb6kdVFPTKbXxt49wdzkAas1ewHzFk7ibRjQfuQPPs"]
SKIP={"So11111111111111111111111111111111111111112","EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v","Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"}
def hist(addr):
    out=[];before=None
    while True:
        u=f"https://api-mainnet.helius-rpc.com/v0/addresses/{addr}/transactions?api-key={rpc.KEY}&limit=100"+(f"&before={before}" if before else "")
        for i in range(6):
            try: r=json.load(urllib.request.urlopen(u,timeout=40)); break
            except Exception: time.sleep(2*(i+1))
        else: break
        if not r: break
        out+=r; before=r[-1]["signature"]
        if len(out)%2000<100: print(addr[:6],len(out),flush=True)
    return out
import os
buys=json.load(open("buys.json")) if os.path.exists("buys.json") else {}
for w in ([] if buys else W):
    H=hist(w)
    for t in reversed(H):  # oldest first
        if t.get("transactionError"): continue
        got=[x for x in t["tokenTransfers"] if x["toUserAccount"]==w and x["mint"] not in SKIP]
        if not got: continue
        spent=-sum(a["nativeBalanceChange"] for a in t["accountData"] if a["account"]==w)/1e9
        if spent<=0.01: continue  # not a buy
        m=got[0]["mint"]
        buys.setdefault(m,{})
        if w not in buys[m]: buys[m][w]=dict(slot=t["slot"],sig=t["signature"],sol=round(spent,4),tok=got[0]["tokenAmount"],source=t["source"],time=t["timestamp"])
json.dump(buys,open("buys.json","w"))
print("distinct coins bought:",len(buys),flush=True)
sys.exit(0)
def creation(m):
    first=min(buys[m].values(),key=lambda x:x["slot"])
    b=first["sig"];n=0;last=None
    for i in range(15):
        s=sigs(m,b)
        if not s: break
        n+=len(s); b=s[-1]["signature"]; last=s[-1]
        if len(s)<1000: return m,(last["slot"],n)
    return m,(None,n)
with ThreadPoolExecutor(6) as ex: C=dict(ex.map(creation,list(buys)))
rows=[]
for m,by in buys.items():
    f=min(by.values(),key=lambda x:x["slot"])
    cs,n=C[m]
    rows.append(dict(mint=m,first_buy_slot=f["slot"],first_buy_time=f["time"],create_slot=cs,delay_slots=(f["slot"]-cs) if cs else None,
        txs_before=n,buy_sol=f["sol"],entry_mcap_sol=round(f["sol"]/f["tok"]*1e9,1) if f["tok"] else None,source=f["source"],wallets=len(by)))
json.dump(rows,open("coins.json","w"),indent=1)
print("saved",len(rows))
