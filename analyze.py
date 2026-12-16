"""Which signals separate the fleet's early picks from random launches? Then: a simple rule + how well it works."""
import json
import statistics as st
import sys

rows = [json.loads(l) for l in open("dataset.jsonl", encoding="utf-8")]
P = [r for r in rows if r["label"] == 1]
N = [r for r in rows if r["label"] == 0]
POOL = json.load(open("jobs.json", encoding="utf-8"))["pool"] if len(sys.argv) < 2 else int(sys.argv[1])
NEG_SAMPLED = sum(1 for j in json.load(open("jobs.json", encoding="utf-8"))["jobs"] if j[3] == 0)
print(f"positives {len(P)}  negatives {len(N)}  (launches in window {POOL:,})\n")

NUM = ["n_tx", "n_failed", "fail_ratio", "n_buy", "n_sell", "uniq_buyers", "sol_in", "sol_out", "curve_sol", "dev_pct",
       "block0_buyers", "block0_pct", "top1_pct", "top5_pct", "tx_per_sec", "jito_bundle_txs", "desc_len", "delay"]
BOOL = [k for k in P[0] if k.startswith(("has_", "tool_", "twitter_is"))]


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))]


print(f"{'feature':16} {'picks p25/med/p75':>26} {'random p25/med/p75':>26}")
for k in NUM:
    a, b = [r[k] for r in P], [r[k] for r in N]
    print(f"{k:16} {q(a,.25):>8} {q(a,.5):>8} {q(a,.75):>8} {q(b,.25):>8} {q(b,.5):>8} {q(b,.75):>8}")
print()
for k in BOOL:
    a, b = sum(r[k] for r in P) / len(P), sum(r[k] for r in N) / len(N)
    print(f"{k:22} picks {a*100:5.1f}%   random {b*100:5.1f}%   lift {a/max(b,1e-9):5.1f}x")


def evaluate(rule, name):
    tp = sum(1 for r in P if rule(r))
    fp = sum(1 for r in N if rule(r))
    recall = tp / len(P)
    fp_rate = fp / len(N)
    alerts_per_day = fp_rate * POOL / 4 + tp / 4  # window = 4 days
    prec = (tp / 4) / alerts_per_day if alerts_per_day else 0
    print(f"{name:55} catches {recall*100:5.1f}% of picks | random hit rate {fp_rate*100:6.2f}% "
          f"| ~{alerts_per_day:,.0f} alerts/day | ~{prec*100:4.1f}% are their picks")


print("\nrules (thresholds measured at the same delay the fleet bought):")
for t in (20, 50, 100, 200):
    evaluate(lambda r, t=t: r["n_tx"] >= t, f"n_tx >= {t}")
for t in (5, 10, 20):
    evaluate(lambda r, t=t: r["curve_sol"] >= t, f"curve_sol >= {t}")
for t in (10, 20, 40):
    evaluate(lambda r, t=t: r["uniq_buyers"] >= t, f"uniq_buyers >= {t}")
for t in (0.3, 0.5):
    evaluate(lambda r, t=t: r["fail_ratio"] >= t and r["n_tx"] >= 20, f"fail_ratio >= {t} & n_tx >= 20")
evaluate(lambda r: r["block0_pct"] >= 10, "block0_pct >= 10")
evaluate(lambda r: r["n_tx"] >= 100 and r["curve_sol"] >= 10, "n_tx >= 100 & curve_sol >= 10")
evaluate(lambda r: r["n_tx"] >= 100 and r["curve_sol"] >= 10 and r["uniq_buyers"] >= 15, "n_tx>=100 & curve>=10 & buyers>=15")
evaluate(lambda r: r["n_tx"] >= 200 and r["curve_sol"] >= 15, "n_tx >= 200 & curve_sol >= 15")

# small decision tree for a data-driven rule, if sklearn is available
try:
    from sklearn.tree import DecisionTreeClassifier, export_text
    X = [[r[k] for k in NUM if k != "delay"] + [int(r[k]) for k in BOOL] for r in rows]
    y = [r["label"] for r in rows]
    names = [k for k in NUM if k != "delay"] + BOOL
    clf = DecisionTreeClassifier(max_depth=3, min_samples_leaf=15, class_weight="balanced", random_state=0).fit(X, y)
    print("\ndecision tree (depth 3):\n" + export_text(clf, feature_names=names))
except ImportError:
    print("\n(sklearn not installed - skipping tree)")
