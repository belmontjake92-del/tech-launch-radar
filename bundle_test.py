"""Were the fleet's early buys bundled more often than launches in general?"""
import json,os,random,sys,time
from concurrent.futures import ThreadPoolExecutor
from rpc import sigs, tx
from bundlebot import jito_bundle, buy_of, get_tx
MA="TSLvdd1pWpHVjahSpsvCXUbgwsL3JAcvokwaKt1eokM"
def find_create(mint, before):
    b=before; last=None
    for i in range(15):
        s=sigs(mint,b)
        if not s: break
        last=s[-1]; b=s[-1]["signature"]
        allsl=s
        if len(s)<1000: break
    return last
def analyze(mint, create_sig, create_slot, block_sigs):
    t=get_tx(create_sig,4)
    if not t: return None
    creator=t["transaction"]["message"]["accountKeys"][0]["pubkey"]
    b=jito_bundle(create_sig,2)
    bsigs=set(b["txSignatures"])-{create_sig} if b else set()
    buyers={}
    for s in (bsigs|set(block_sigs)):
        tt=get_tx(s,3)
        r=buy_of(tt,mint) if tt else None
        if r and r[0]!=creator:
            e=buyers.setdefault(r[0],[0,False]); e[0]+=r[1]; e[1]|= s in bsigs
    pct=sum(v[0] for v in buyers.values())/1e7
    jpct=sum(v[0] for v in buyers.values() if v[1])/1e7
    return dict(mint=mint,jito=bool(b),bundle_txs=len(b["txSignatures"]) if b else 0,block0_buyers=len(buyers),
                block0_pct=round(pct,2),jito_bundle_pct=round(jpct,2),bundled=bool(jpct>0 or len(buyers)>=2))
def early_one(e):
    buys=BUYS[e["mint"]]; f=min(buys.values(),key=lambda x:x["slot"])
    # walk back to creation, keep sigs in creation slot
    b=f["sig"]; page=[]
    for i in range(15):
        s=sigs(e["mint"],b)
        if not s: break
        page=s; b=s[-1]["signature"]
        if len(s)<1000: break
    if not page: return None
    c=page[-1]; block=[x["signature"] for x in page if x["slot"]==c["slot"] and not x["err"] and x["signature"]!=c["signature"]]
    r=analyze(e["mint"],c["signature"],c["slot"],block)
    if r: r.update(symbol=e["symbol"],delay_sec=e["delay_sec"],group="early")
    return r
def control_sigs(n):
    out=[];b=None
    lo=min(e["created"] for e in EARLY); hi=max(e["created"] for e in EARLY)
    # page creates back through the same window, sample evenly
    while True:
        s=sigs(MA,b); 
        if not s: break
        b=s[-1]["signature"]
        out+=[x for x in s if not x["err"] and lo<=x["blockTime"]<=hi]
        if s[-1]["blockTime"]<lo or len(out)>40000: break
    random.seed(1); return random.sample(out,min(n,len(out)))
def control_one(x):
    t=get_tx(x["signature"],4)
    if not t: return None
    mint=next((bb["mint"] for bb in t["meta"]["postTokenBalances"] if bb["mint"]!="So11111111111111111111111111111111111111112"),None)
    if not mint: return None
    # creation-slot txs: oldest page of the mint
    b=None; page=[]
    for i in range(30):
        s=sigs(mint,b)
        if not s: break
        page=s; b=s[-1]["signature"]
        if len(s)<1000: break
    else: return None
    block=[y["signature"] for y in page if y["slot"]==t["slot"] and not y["err"] and y["signature"]!=x["signature"]]
    r=analyze(mint,x["signature"],t["slot"],block)
    if r: r.update(group="control")
    return r
BUYS=json.load(open("buys.json")); EARLY=json.load(open("early.json",encoding="utf-8"))
which=sys.argv[1]
if which=="early":
    with ThreadPoolExecutor(6) as ex: R=[r for r in ex.map(early_one,EARLY) if r]
else:
    cs=control_sigs(int(sys.argv[2])); print("control pool sampled",len(cs),flush=True)
    with ThreadPoolExecutor(6) as ex: R=[r for r in ex.map(control_one,cs) if r]
json.dump(R,open(f"bundle_{which}.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
print(which,len(R),"bundled",sum(r["bundled"] for r in R),"jito",sum(r["jito"] for r in R))
