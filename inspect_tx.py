import json,collections,random,sys
from rpc import tx
d=json.load(open("wallet_sigs.json"))
W=list(d)
S={w:{x["signature"] for x in v} for w,v in d.items()}
shared=list(set.intersection(*S.values()))
JITO={"96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5","HFqU5x63VTqvQss8hp11i4wVV8bD44PvwucfZ2bU7gRe","Cw8CFyM9FkoMi7K7Crf6HNQqf4uEMzpKw6QNghXLvLkY","ADaUMid9yfUytqMBgopwjb2DTLSokTSzL1zt6iGPaS49","DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWNDXjh","ADuUkR4vqLUMWXxW9gh6D6L8pMSawimctcNZ5pGwDcEt","DttWaMuVvTiduZRnguLF7jNxTgiMBZ1hyAumKUiL2KRL","3AVi9Tg9Uo68tJfuvoKvqKNWKc5wPdSSdeBnizKZ6jT"}
cache={}
def get(s):
    if s not in cache: cache[s]=tx(s)
    return cache[s]
def summarize(s):
    t=get(s)
    if not t: return None
    m=t["transaction"]["message"]; meta=t["meta"]
    keys=[k["pubkey"] for k in m["accountKeys"]]
    signers=[k["pubkey"] for k in m["accountKeys"] if k.get("signer")]
    progs=set()
    xfers=[]
    def walk(ins):
        for i in ins:
            progs.add(i.get("programId"))
            p=i.get("parsed")
            if isinstance(p,dict) and p.get("type")=="transfer" and i.get("program")=="system":
                xfers.append((p["info"]["source"],p["info"]["destination"],p["info"]["lamports"]))
    walk(m["instructions"])
    for g in meta.get("innerInstructions") or []: walk(g["instructions"])
    return dict(sig=s,slot=t["slot"],fee=meta["fee"],signers=signers,progs=sorted(progs),xfers=xfers,
                jito=[x for x in xfers if x[1] in JITO],logs=(meta.get("logMessages") or [])[:3],err=meta["err"])
sample=shared[:4]
for w in W: sample+= [x["signature"] for x in random.sample(d[w],4)]
res=[summarize(s) for s in sample]
json.dump(res,open("sample.json","w"),indent=1)
for r in res:
    if not r: continue
    print("----",r["sig"][:12],"slot",r["slot"],"fee",r["fee"],"err",r["err"])
    print(" signers:",[x[:6] for x in r["signers"]])
    print(" progs:",r["progs"])
    for x in r["xfers"]: print("  xfer",x[0][:6],"->",x[1],x[2]/1e9)
