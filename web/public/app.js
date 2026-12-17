// All coin text comes from whoever launched the coin: it is only ever set with textContent,
// and links are only used when they are http(s).
const $ = (id) => document.getElementById(id);
const POLL_MS = 15000;
let alerts = [];
let seen = new Set();
let first = true;
let timer = null;

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function safeHref(u) {
  try {
    const x = new URL(u);
    return x.protocol === "https:" || x.protocol === "http:" ? x.href : null;
  } catch {
    return null;
  }
}

function a(label, href) {
  const ok = safeHref(href);
  if (!ok) return null;
  const e = el("a", "lnk", label);
  e.href = ok;
  e.target = "_blank";
  e.rel = "noopener noreferrer nofollow";
  return e;
}

function ago(ts) {
  const s = Math.max(0, Math.round((Date.now() - ts) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

const risk = (p) => (p > 25 ? "high" : p >= 10 ? "mid" : "low");
const PASS_GRADES = new Set(["high-end", "solid"]);
const TYPE_CLASS = { "instant graduation": "t-grad", "block-0 bundle": "t-b0", "early cluster": "t-cluster", "big dev buy": "t-dev", clean: "t-clean" };
const PAD = {
  "pump.fun": ["pump.fun", (m) => `https://pump.fun/coin/${m}`],
  raydium: ["Raydium", (m) => `https://raydium.io/launchpad/token/?mint=${m}`],
  meteora: ["Meteora", (m) => `https://jup.ag/tokens/${m}`],
};
const padOf = (x) => (PAD[x.launchpad] ? x.launchpad : "pump.fun");
const labelsOf = (x) => (Array.isArray(x.labels) && x.labels.length ? x.labels : [x.launch_type || "clean"]);
const earlyPct = (x) => (typeof x.early_pct === "number" ? x.early_pct : x.bundle_pct || 0);
const fmt = (n, d = 2) => Number(n || 0).toLocaleString(undefined, { maximumFractionDigits: d });

function card(x) {
  const li = el("li", `card risk-${risk(earlyPct(x))}`);
  li.dataset.mint = x.mint;

  const head = el("div", "head");
  const title = el("div", "title");
  title.append(el("span", "name", x.name || "unnamed"), el("span", "sym", x.symbol ? `$${x.symbol}` : ""));
  const when = el("time", "when", ago(x.ts));
  when.dataset.ts = x.ts;
  when.title = new Date(x.ts).toLocaleString();
  head.append(title, when);

  const brief = el("p", "brief", x.what_it_is || "No description.");

  const tags = el("div", "tags");
  tags.append(el("span", `tag pad p-${padOf(x).split(".")[0]}`, PAD[padOf(x)][0]));
  for (const l of labelsOf(x)) tags.append(el("span", `tag type ${TYPE_CLASS[l] || "t-clean"}`, l));
  if (x.grade && x.grade !== "unrated") tags.append(el("span", `tag grade g-${x.grade.split("-")[0]}`, x.grade));
  if (x.category) tags.append(el("span", "tag", x.category));
  tags.append(el("span", `tag built b-${(x.built_vs_promised || "unclear").split(" ")[0]}`, x.built_vs_promised || "unclear"));
  if (x.method === "keywords") tags.append(el("span", "tag dim", "keyword match"));

  const flags = Array.isArray(x.red_flags) && x.red_flags.length ? el("p", "flags", `Red flags: ${x.red_flags.join(" · ")}`) : null;

  const meter = el("div", "meter");
  const bar = el("div", "bar");
  const fill = el("span");
  fill.style.width = `${Math.min(100, earlyPct(x))}%`;
  bar.append(fill);
  meter.append(el("span", "pct", `${fmt(earlyPct(x))}%`), el("span", "lbl", "of supply bought by other wallets in blocks 0–5"), bar);

  const facts = el("dl", "facts");
  const fact = (k, v) => facts.append(el("dt", "", k), el("dd", "", v));
  fact("Dev buy", `${fmt(x.dev_pct)}% · ${fmt(x.dev_sol, 3)} SOL`);
  fact("Block 0", `${fmt(x.bundle_pct)}% · ${fmt(x.block0_buyers, 0)} wallets · ${fmt(x.bundle_sol)} SOL`);
  if (typeof x.early_buyers === "number") fact("Blocks 0–5", `${fmt(x.early_pct)}% · ${fmt(x.early_buyers, 0)} wallets · ${fmt(x.early_sol)} SOL`);
  fact("Jito", x.jito ? `yes · ${fmt(x.bundle_txs, 0)} txs · tip ${fmt(x.tip_sol, 4)}` : "no");

  const links = el("div", "links");
  for (const [l, h] of [["X", x.twitter], ["Site", x.website], ["Telegram", x.telegram]]) {
    const n = a(l, h);
    if (n) links.append(n);
  }
  links.append(el("span", "sep"));
  for (const [l, h] of [
    [PAD[padOf(x)][0], PAD[padOf(x)][1](x.mint)],
    ["Axiom", `https://axiom.trade/meme/${x.mint}`],
    ["GMGN", `https://gmgn.ai/sol/token/${x.mint}`],
    ["Solscan", `https://solscan.io/token/${x.mint}`],
  ]) links.append(a(l, h));

  const mint = el("button", "mint", x.mint);
  mint.type = "button";
  mint.title = "Copy mint";
  mint.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(x.mint);
      mint.classList.add("copied");
      setTimeout(() => mint.classList.remove("copied"), 1200);
    } catch {}
  });

  li.append(...[head, brief, tags, flags, meter, facts, links, mint].filter(Boolean));
  return li;
}

function filtered() {
  const q = $("q").value.trim().toLowerCase();
  const built = $("f-built").value;
  const type = $("f-type").value;
  const pad = $("f-pad").value;
  const jito = $("f-jito").checked;
  return alerts.filter((x) => {
    if (!PASS_GRADES.has(x.grade)) return false; // only coins Claude graded high-end or solid
    if (built && x.built_vs_promised !== built) return false;
    // "flagged" = an early-buy pattern, or a clean launch Claude graded high-end
    if (type === "flagged" && labelsOf(x).every((l) => l === "clean") && x.grade !== "high-end") return false;
    if (pad && padOf(x) !== pad) return false;
    if (type && type !== "flagged" && !labelsOf(x).includes(type)) return false;
    if (jito && !x.jito) return false;
    if (q && !`${x.name} ${x.symbol} ${x.what_it_is} ${x.category}`.toLowerCase().includes(q)) return false;
    return true;
  });
}

function render(fresh = new Set()) {
  const feed = $("feed");
  const list = filtered();
  feed.replaceChildren(
    ...list.map((x) => {
      const c = card(x);
      if (fresh.has(x.mint)) c.classList.add("new");
      return c;
    })
  );
  $("empty").hidden = list.length > 0;
  $("empty").textContent = alerts.some((x) => PASS_GRADES.has(x.grade)) ? "Nothing matches these filters." : "No high-end tech launches yet. Expect a handful a day; new ones appear here within seconds.";
}

function beep() {
  try {
    const ctx = new AudioContext();
    const o = ctx.createOscillator();
    const g = ctx.createGain();
    o.frequency.value = 880;
    g.gain.setValueAtTime(0.08, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.25);
    o.connect(g).connect(ctx.destination);
    o.start();
    o.stop(ctx.currentTime + 0.25);
  } catch {}
}

function status(hb, now) {
  const dot = document.querySelector("#status .dot");
  const t = $("status-text");
  if (!hb) {
    dot.className = "dot off";
    t.textContent = "bot offline";
    return;
  }
  const age = Math.round((now - hb.ts) / 1000);
  const live = age < 180;
  dot.className = `dot ${live ? "on" : "off"}`;
  t.textContent = live ? `bot live · checked ${age}s ago` : `bot quiet for ${Math.round(age / 60)}m`;
  $("s-seen").textContent = fmt(hb.seen, 0);
  $("s-bundled").textContent = fmt(hb.bundled, 0);
  $("s-tech").textContent = fmt(hb.tech, 0);
  $("s-cls").textContent = hb.classifier === "claude" ? "Claude" : "Keywords";
}

async function load() {
  try {
    const r = await fetch("/api/alerts", { credentials: "same-origin", cache: "no-store" });
    if (r.status === 401) return showLogin();
    if (!r.ok) {
      // Logged in, but the server can't serve alerts: show the dashboard with the reason, not the login screen.
      showApp();
      $("status-text").textContent = r.status === 503 ? "storage not set up yet" : `error ${r.status}`;
      return;
    }
    const data = await r.json();
    alerts = Array.isArray(data.alerts) ? data.alerts : [];
    const fresh = new Set();
    for (const x of alerts) if (!seen.has(x.mint)) { fresh.add(x.mint); seen.add(x.mint); }
    if (!first && fresh.size && $("f-sound").checked) beep();
    if (!first && fresh.size) document.title = `(${fresh.size}) Tech Launch Radar`;
    render(first ? new Set() : fresh);
    status(data.heartbeat, data.now);
    first = false;
    showApp();
  } catch {
    $("status-text").textContent = "offline, retrying…";
  }
}

function showLogin() {
  clearInterval(timer);
  timer = null;
  $("app").hidden = true;
  $("login").hidden = false;
  $("pw").focus();
}

function showApp() {
  $("login").hidden = true;
  $("app").hidden = false;
  if (!timer) timer = setInterval(load, POLL_MS);
}

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("login-err").textContent = "";
  const r = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password: $("pw").value }),
  });
  if (r.ok) {
    $("pw").value = "";
    first = true;
    load();
  } else {
    const j = await r.json().catch(() => ({}));
    $("login-err").textContent = j.error || "login failed";
  }
});

$("logout").addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" });
  alerts = [];
  seen = new Set();
  showLogin();
});

for (const id of ["q", "f-built", "f-type", "f-pad", "f-jito"]) $(id).addEventListener("input", () => render());
document.addEventListener("visibilitychange", () => { if (!document.hidden) document.title = "Tech Launch Radar"; });
setInterval(() => document.querySelectorAll("time.when").forEach((t) => (t.textContent = ago(Number(t.dataset.ts)))), 5000);

load();
