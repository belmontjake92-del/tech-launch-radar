import json,sys
from rpc import sigs
W=["DA1dom2yTnLbRzsR2tBUFnQXnZv5vKgEAG4ze6SEthcU","9HtipyWJ1dwPzeNfyvfoQqQ76zMJGy4FHnfryxeuk6f1","EQbb6kdVFPTKbXxt49wdzkAas1ewHzFk7ibRjQfuQPPs"]
out={}
for w in W:
    a=[];b=None
    for p in range(10):
        s=sigs(w,b)
        if not s: break
        a+=s;b=s[-1]["signature"]
        if len(s)<1000: break
    out[w]=a
    print(w,len(a),"newest",a[0]["slot"] if a else None,"oldest",a[-1]["slot"] if a else None, "blockTime range",a[-1].get("blockTime"),a[0].get("blockTime"),flush=True)
json.dump(out,open("wallet_sigs.json","w"))
