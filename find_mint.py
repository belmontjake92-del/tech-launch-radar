import json,sys
from concurrent.futures import ThreadPoolExecutor
from rpc import tx
MINT="Agr56DXmmYX7wHcqvSGJweXFrSwGv3d6wbjmVqkxpump"
d=json.load(open("wallet_sigs.json"))
N=int(sys.argv[1]) if len(sys.argv)>1 else 800
found={}
def chk(s):
    t=tx(s)
    if not t: return None
    raw=json.dumps(t)
    return (s,t) if MINT in raw else None
for w,v in d.items():
    sl=[x["signature"] for x in v[:N]]
    with ThreadPoolExecutor(6) as ex:
        hits=[r for r in ex.map(chk,sl) if r]
    found[w]=[h[0] for h in hits]
    print(w[:6],"checked",len(sl),"hits",len(hits), "oldest checked blockTime", v[min(N,len(v))-1]["blockTime"],flush=True)
    for s,t in hits: json.dump(t,open(f"hit_{s[:10]}.json","w"))
json.dump(found,open("mint_hits.json","w"),indent=1)
