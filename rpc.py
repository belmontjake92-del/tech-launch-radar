import json, time, urllib.request, os
def _load_env(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")):
    if os.path.exists(path):
        for line in open(path):
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))
_load_env()
KEY = os.environ.get("HELIUS_API_KEY", "")
if KEY and KEY != "paste-your-key-here":
    RPC = f"https://mainnet.helius-rpc.com/?api-key={KEY}"
else:
    RPC = os.environ.get("RPC_URL", "https://api.mainnet-beta.solana.com")
def call(method, params, retries=8):
    body = json.dumps({"jsonrpc":"2.0","id":1,"method":method,"params":params}).encode()
    for i in range(retries):
        try:
            req = urllib.request.Request(RPC, body, {"Content-Type":"application/json"})
            r = json.load(urllib.request.urlopen(req, timeout=30))
            if "error" in r:
                if r["error"].get("code") in (429, -32005): time.sleep(2*(i+1)); continue
                raise RuntimeError(r["error"])
            return r["result"]
        except urllib.error.HTTPError as e:
            if e.code in (429,502,503): time.sleep(2*(i+1)); continue
            raise
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(2*(i+1)); continue
    raise RuntimeError("rate limited")
def sigs(addr, before=None, limit=1000):
    p = {"limit": limit}
    if before: p["before"] = before
    return call("getSignaturesForAddress", [addr, p])
def tx(sig):
    return call("getTransaction", [sig, {"encoding":"jsonParsed","maxSupportedTransactionVersion":1}])
