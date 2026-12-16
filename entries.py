import json,sys
from concurrent.futures import ThreadPoolExecutor
from rpc import tx, sigs
W=sys.argv[2] if len(sys.argv)>2 else "DA1dom2yTnLbRzsR2tBUFnQXnZv5vKgEAG4ze6SEthcU"
d=json.load(open("wallet_sigs.json"))[W]
N=int(sys.argv[1])
def first_buy(s):
    t=tx(s["signature"])
    if not t or t["meta"]["err"]: return None
    logs=" ".join(t["meta"]["logMessages"] or [])
    if "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P" not in logs or "Create" not in logs: return None  # ATA create
    pre={b["mint"] for b in t["meta"]["preTokenBalances"] if b["owner"]==W}
    post=[b for b in t["meta"]["postTokenBalances"] if b["owner"]==W and b["mint"] not in pre and b["mint"]!="So11111111111111111111111111111111111111112"]
    if not post: return None
    keys=[k["pubkey"] for k in t["transaction"]["message"]["accountKeys"]]
    sol=-(t["meta"]["postBalances"][0]-t["meta"]["preBalances"][0])/1e9
    tok=float(post[0]["uiTokenAmount"]["uiAmount"] or 0)
    return dict(mint=post[0]["mint"],slot=t["slot"],sig=s["signature"],sol=sol,tok=tok)
done={e["mint"] for e in (json.load(open(sys.argv[3])) if len(sys.argv)>3 else [])}
with ThreadPoolExecutor(10) as ex: E=[e for e in ex.map(first_buy,d[:N]) if e and e["mint"] not in done]
def creation(e):
    b=e["sig"];n=0
    for i in range(30):
        s=sigs(e["mint"],b)
        if not s: break
        n+=len(s); b=s[-1]["signature"]; last=s[-1]
        if len(s)<1000: break
    else: return {**e,"create_slot":None,"txs_before":n}
    return {**e,"create_slot":last["slot"],"txs_before":n}
with ThreadPoolExecutor(4) as ex: E=list(ex.map(creation,E))
json.dump(E,open(f"entries_{W[:6]}.json","w"),indent=1)
for e in E:
    delay=e["slot"]-e["create_slot"] if e["create_slot"] else None
    mc=e["sol"]/e["tok"]*1e9 if e["tok"] else 0
    print(e["mint"][:10],"delay_slots",delay,"txs_before",e["txs_before"],"buy_sol",round(e["sol"],3),"entry_mcap_SOL",round(mc))
