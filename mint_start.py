import json
from rpc import sigs
MINT="Agr56DXmmYX7wHcqvSGJweXFrSwGv3d6wbjmVqkxpump"
allsig=[]; before=None
for page in range(60):
    s=sigs(MINT,before)
    if not s: break
    allsig+=s; before=s[-1]["signature"]
    print("page",page,len(allsig),s[-1]["slot"],flush=True)
    if len(s)<1000: break
json.dump(allsig,open("mint_sigs.json","w"))
