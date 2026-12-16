import json,collections
from concurrent.futures import ThreadPoolExecutor
from rpc import tx
MINT="Agr56DXmmYX7wHcqvSGJweXFrSwGv3d6wbjmVqkxpump"
NAMES={"6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P":"PumpFun","pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA":"PumpSwap","FLASHX8DrLbgeR8FcfNV1F5krxYcYMUdBkrP1EPBtxB9":"FLASHX8(custom)","ComputeBudget111111111111111111111111111111":"CB","11111111111111111111111111111111":"System","TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA":"Token","TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb":"Token22","ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL":"ATA","pfeeUxB6jkeY1Hxd7CsFCAjcbHA9rWtchMGdZ6VojVZ":"PumpFees","JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4":"Jupiter"}
def summ(sig):
    t=tx(sig); m=t["transaction"]["message"]; meta=t["meta"]
    keys=[k["pubkey"] for k in m["accountKeys"]]
    signers=[k["pubkey"] for k in m["accountKeys"] if k.get("signer")]
    progs=[];xf=[]
    def walk(ins):
        for i in ins:
            progs.append(NAMES.get(i["programId"],i["programId"][:8]))
            p=i.get("parsed")
            if isinstance(p,dict) and p.get("type")=="transfer" and i.get("program")=="system":
                xf.append((p["info"]["source"][:6],p["info"]["destination"][:8],p["info"]["lamports"]/1e9))
    walk(m["instructions"])
    for g in meta.get("innerInstructions") or []: walk(g["instructions"])
    # token delta for MINT per owner
    def bal(l): return {(b["owner"]):float(b["uiTokenAmount"]["uiAmount"] or 0) for b in l if b["mint"]==MINT}
    pre,post=bal(meta["preTokenBalances"]),bal(meta["postTokenBalances"])
    tdelta={o[:6]:round(post.get(o,0)-pre.get(o,0)) for o in set(pre)|set(post) if round(post.get(o,0)-pre.get(o,0))}
    fp=keys[0]; sol=(meta["postBalances"][0]-meta["preBalances"][0])/1e9
    logs=[l for l in meta["logMessages"] if "Instruction:" in l]
    return dict(sig=sig[:10],slot=t["slot"],signer=[s[:6] for s in signers],feeSOL=meta["fee"]/1e9,solDelta=round(sol,4),tok=tdelta,progs=list(dict.fromkeys(progs)),ix=list(dict.fromkeys(logs))[:8],xf=xf)
if __name__=="__main__":
    pre=json.load(open("pre_first.json"))
    crt=pre[-1]["signature"]
    print("=== CREATION ==="); print(json.dumps(summ(crt),indent=1))
    same=[x["signature"] for x in pre if x["slot"]==pre[-1]["slot"]]
    print("txs in creation slot:",len(same))
    print("slot histogram before their buy:",sorted(collections.Counter(x["slot"] for x in pre).items()))
