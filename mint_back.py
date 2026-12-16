import json
from rpc import sigs
m=json.load(open("mint_sigs.json"))
before=m[-1]["signature"]
for page in range(400):
    s=sigs("Agr56DXmmYX7wHcqvSGJweXFrSwGv3d6wbjmVqkxpump",before)
    if not s: break
    m+=s; before=s[-1]["signature"]
    if page%10==0: print(page,len(m),s[-1]["slot"],s[-1]["blockTime"],flush=True)
    if len(s)<1000: break
json.dump(m,open("mint_sigs.json","w"))
print("total",len(m),"oldest slot",m[-1]["slot"],"time",m[-1]["blockTime"],"sig",m[-1]["signature"])
