import json,sys,urllib.request,re
from concurrent.futures import ThreadPoolExecutor
from rpc import call
def assets(mints):
    out=[]
    for i in range(0,len(mints),100):
        out+=call("getAssetBatch",{"ids":mints[i:i+100]})
    return out
GATEWAYS=["https://ipfs.io/ipfs/","https://cloudflare-ipfs.com/ipfs/","https://gateway.pinata.cloud/ipfs/"]
def fetch_json(uri):
    if not uri: return {}
    cands=[uri]
    m=re.search(r"/ipfs/([A-Za-z0-9]+)",uri)
    if m: cands+= [g+m.group(1) for g in GATEWAYS]
    for u in cands:
        try:
            req=urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"})
            return json.load(urllib.request.urlopen(req,timeout=15))
        except Exception: continue
    return {}
def enrich(a):
    c=a.get("content") or {}; md=c.get("metadata") or {}
    uri=c.get("json_uri")
    j=fetch_json(uri)
    links=c.get("links") or {}
    return dict(mint=a["id"],name=md.get("name") or j.get("name"),symbol=md.get("symbol") or j.get("symbol"),
        description=(j.get("description") or md.get("description") or "")[:400],
        twitter=j.get("twitter") or (j.get("extensions") or {}).get("twitter"),
        website=j.get("website") or (j.get("extensions") or {}).get("website") or links.get("external_url"),
        telegram=j.get("telegram") or (j.get("extensions") or {}).get("telegram"),
        uri=uri)
if __name__=="__main__":
    mints=json.load(open(sys.argv[1])); out=sys.argv[2]
    A=[a for a in assets(mints) if a]
    with ThreadPoolExecutor(10) as ex: M=list(ex.map(enrich,A))
    json.dump(M,open(out,"w",encoding="utf-8"),indent=1,ensure_ascii=False)
    print(len(M),"with twitter",sum(1 for m in M if m["twitter"]),"with website",sum(1 for m in M if m["website"]))
