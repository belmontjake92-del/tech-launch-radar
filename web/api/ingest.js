// The bot posts here. Everything in an alert comes from whoever launched the coin,
// so it is reduced to a fixed set of typed, length-capped fields before it is stored.
import { isBot } from "../lib/auth.js";
import { store, requireStore } from "../lib/store.js";

const MINT = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;
const BUILT = ["live product", "site or demo only", "just a claim", "unclear"];
const GRADES = ["high-end", "solid", "low-effort", "not-tech", "unrated"];
const TYPES = ["instant graduation", "block-0 bundle", "early cluster", "big dev buy", "pre-grad big buy", "clean"];
const LAUNCHPADS = ["pump.fun", "raydium", "meteora"];

const str = (v, max) => (typeof v === "string" ? v.replace(/[\u0000-\u001f\u007f]/g, " ").trim().slice(0, max) : "");
const num = (v, lo = 0, hi = 1e9) => (typeof v === "number" && Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : 0);
const flagList = (v) => (Array.isArray(v) ? v.filter((f) => typeof f === "string").slice(0, 6).map((f) => str(f, 80)) : []);
// Picture shown on the site: https only (no http, data: or javascript:), no credentials in the address.
function image(v) {
  const s = str(v, 400);
  try {
    const u = new URL(s);
    return u.protocol === "https:" && !u.username && !u.password ? u.href : "";
  } catch {
    return "";
  }
}
function link(v) {
  const s = str(v, 300);
  try {
    const u = new URL(s);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : "";
  } catch {
    return "";
  }
}

// Pre-graduation big buy: numbers only, plus the buyer's address if it looks like one.
function grad(g) {
  if (!g || typeof g !== "object") return null;
  return {
    buy_pct: num(g.buy_pct, 0, 100),
    buy_sol: num(g.buy_sol, 0, 1e6),
    progress_before: num(g.progress_before, 0, 100),
    progress_after: num(g.progress_after, 0, 100),
    age_days: num(g.age_days, 0, 1e5),
    age_known: g.age_known === true,
    quiet_trades: num(g.quiet_trades, 0, 1e6),
    top10_pct: num(g.top10_pct, 0, 100),
    buyer: MINT.test(g.buyer || "") ? g.buyer : "",
  };
}

export function cleanAlert(a) {
  if (!a || typeof a !== "object" || !MINT.test(a.mint || "")) return null;
  return {
    mint: a.mint,
    ts: num(a.ts, 0, 4e12) || Date.now(),
    name: str(a.name, 80),
    symbol: str(a.symbol, 24),
    what_it_is: str(a.what_it_is, 600),
    built_vs_promised: BUILT.includes(a.built_vs_promised) ? a.built_vs_promised : "unclear",
    category: str(a.category, 40),
    grade: GRADES.includes(a.grade) ? a.grade : "unrated",
    red_flags: flagList(a.red_flags),
    serious_flags: flagList(a.serious_flags),
    reason: str(a.reason, 300),
    method: a.method === "claude" ? "claude" : "keywords",
    bundle_pct: num(a.bundle_pct, 0, 100),
    jito: a.jito === true,
    bundle_txs: num(a.bundle_txs, 0, 100),
    tip_sol: num(a.tip_sol, 0, 1000),
    jito_bundle_pct: num(a.jito_bundle_pct, 0, 100),
    dev_pct: num(a.dev_pct, 0, 100),
    dev_sol: num(a.dev_sol, 0, 1e6),
    block0_buyers: num(a.block0_buyers, 0, 1000),
    bundle_sol: num(a.bundle_sol, 0, 1e6),
    early_buyers: num(a.early_buyers, 0, 1000),
    early_pct: num(a.early_pct, 0, 100),
    early_sol: num(a.early_sol, 0, 1e6),
    launch_type: TYPES.includes(a.launch_type) ? a.launch_type : "clean",
    launchpad: LAUNCHPADS.includes(a.launchpad) ? a.launchpad : "pump.fun",
    labels: Array.isArray(a.labels) ? [...new Set(a.labels.filter((l) => TYPES.includes(l)))].slice(0, 5) : [],
    twitter: link(a.twitter),
    website: link(a.website),
    telegram: link(a.telegram),
    image: image(a.image),
    grad: grad(a.grad),
  };
}

export function cleanHeartbeat(h) {
  h = h && typeof h === "object" ? h : {};
  return {
    ts: Date.now(),
    started: num(h.started, 0, 4e12),
    seen: num(h.seen),
    bundled: num(h.bundled),
    tech: num(h.tech),
    classifier: h.classifier === "claude" ? "claude" : "keywords",
  };
}

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "POST") return res.status(405).json({ error: "method not allowed" });
  if (!isBot(req)) return res.status(401).json({ error: "unauthorized" });
  if (!requireStore(res)) return;
  const body = req.body || {};
  try {
    if (body.type === "heartbeat") {
      await store.setHeartbeat(cleanHeartbeat(body.heartbeat));
      return res.status(200).json({ ok: true });
    }
    if (body.type === "alert") {
      const alert = cleanAlert(body.alert);
      if (!alert) return res.status(400).json({ error: "bad alert" });
      await store.addAlert(alert);
      return res.status(200).json({ ok: true });
    }
  } catch (e) {
    console.error("storage:", e.message);
    return res.status(502).json({ error: "storage error" });
  }
  return res.status(400).json({ error: "unknown type" });
}
