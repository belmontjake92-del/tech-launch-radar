import json,sys,urllib.request,re
from concurrent.futures import ThreadPoolExecutor
from rpc import call
def assets(mints):
    out=[]
    for i in range(0,len(mints),100):
        out+=call("getAssetBatch",{"ids":mints[i:i+100]})
    return out
# ipfs.io and dweb.link stopped serving files directly (Dec 2026: "service worker gateway only"), and
# cloudflare-ipfs.com is gone, so IPFS links are read through gateways that still answer, fastest first.
GATEWAYS=["https://ipfs.filebase.io/ipfs/","https://4everland.io/ipfs/","https://gateway.pinata.cloud/ipfs/"]
DEAD_GATEWAYS=re.compile(r"^https?://(?:[a-z0-9-]+\.)*(?:ipfs\.io|dweb\.link|cloudflare-ipfs\.com)/",re.I)
_CID=re.compile(r"(?:/ipfs/|^ipfs://)([A-Za-z0-9]{40,})")
def image_url(uri):
    """Picture address the site can show: IPFS pictures through a working gateway, other https as is, else ''."""
    if not isinstance(uri,str) or len(uri)>400: return ""
    m=_CID.search(uri)
    if m: return GATEWAYS[0]+m.group(1)+uri[m.end():].split("?")[0][:100]
    return uri if uri.startswith("https://") else ""
def fetch_json(uri):
    if not uri: return {}
    m=_CID.search(uri)
    cands=[g+m.group(1) for g in GATEWAYS] if m else []
    if uri.startswith(("http://","https://")) and not DEAD_GATEWAYS.match(uri):
        cands.insert(0 if not m else len(cands),uri)
    for u in cands:
        try:
            req=urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"})
            j=json.load(urllib.request.urlopen(req,timeout=8 if "pinata" in u else 5))
            if isinstance(j,dict): return j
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
