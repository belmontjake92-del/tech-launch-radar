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
const TYPE_CLASS = { "instant graduation": "t-grad", "block-0 bundle": "t-b0", "early cluster": "t-cluster", "big dev buy": "t-dev", "pre-grad big buy": "t-pregrad", clean: "t-clean" };
const PAD = {
  "pump.fun": ["pump.fun", (m) => `https://pump.fun/coin/${m}`],
  raydium: ["Raydium", (m) => `https://raydium.io/launchpad/token/?mint=${m}`],
  meteora: ["Meteora", (m) => `https://jup.ag/tokens/${m}`],
};
const padOf = (x) => (PAD[x.launchpad] ? x.launchpad : "pump.fun");
const labelsOf = (x) => (Array.isArray(x.labels) && x.labels.length ? x.labels : [x.launch_type || "clean"]);
const earlyPct = (x) => (typeof x.early_pct === "number" ? x.early_pct : x.bundle_pct || 0);
const fmt = (n, d = 2) => Number(n || 0).toLocaleString(undefined, { maximumFractionDigits: d });

// Alerts from before Opus marked serious flags: fall back to the wording of the red flags.
const SERIOUS_WORDS = /impersonat|government|third-party|deployer|not affiliated|unaffiliated|someone else's|another project's|random user|tweet-deployed|deployed from|official token|retired|discontinued|copied from|honeypot|hidden tax|fake/i;
function seriousOf(x) {
  if (Array.isArray(x.serious_flags)) return x.serious_flags;
  return (Array.isArray(x.red_flags) ? x.red_flags : []).filter((f) => SERIOUS_WORDS.test(f));
}

const SVG = {
  x: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M17.75 3h3.07l-6.7 7.66L22 21h-6.17l-4.83-6.32L5.47 21H2.4l7.17-8.2L2 3h6.33l4.37 5.77L17.75 3Zm-1.08 16.2h1.7L7.4 4.73H5.58l11.09 14.47Z"/></svg>',
  web: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" d="M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm-9 9h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3Z"/></svg>',
  tg: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M21.5 4.2 18.4 19c-.2 1-.9 1.3-1.7.8l-4.6-3.4-2.2 2.1c-.3.3-.5.5-1 .5l.3-4.7 8.6-7.8c.4-.3-.1-.5-.6-.2L6.6 13 2 11.6c-1-.3-1-1 .2-1.5L20.2 3c.8-.3 1.6.2 1.3 1.2Z"/></svg>',
};

function icon(kind, href, label) {
  const ok = safeHref(href);
  if (!ok) return null;
  const e = el("a", "ico");
  e.href = ok;
  e.target = "_blank";
  e.rel = "noopener noreferrer nofollow";
  e.title = label;
  e.setAttribute("aria-label", label);
  e.innerHTML = SVG[kind]; // fixed markup above, never coin data
  return e;
}

// IPFS logos: if one gateway refuses (busy or rate-limited), try the next.
const IPFS_GATEWAYS = ["https://ipfs.filebase.io/ipfs/", "https://4everland.io/ipfs/", "https://gateway.pinata.cloud/ipfs/"];
function logoSources(src) {
  const m = /\/ipfs\/([A-Za-z0-9]{40,}.*)$/.exec(src);
  return m ? [src, ...IPFS_GATEWAYS.map((g) => g + m[1]).filter((u) => u !== src)] : [src];
}

function avatar(x) {
  const box = el("div", "pic");
  const letter = el("span", "letter", (x.symbol || x.name || "?").slice(0, 1).toUpperCase());
  box.append(letter);
  const src = safeHref(x.image);
  if (src && src.startsWith("https://")) {
    const tries = logoSources(src);
    const img = new Image();
    img.alt = "";
    img.loading = "lazy";
    img.decoding = "async";
    img.referrerPolicy = "no-referrer";
    img.addEventListener("load", () => letter.remove());
    img.addEventListener("error", () => {
      tries.shift();
      if (tries.length) setTimeout(() => { img.src = tries[0]; }, 400);
      else img.remove();
    });
    img.src = tries[0];
    box.append(img);
  }
  return box;
}

function details(x) {
  const d = el("div", "details");
  d.append(el("p", "brief-full", x.what_it_is || "No description."));
  const serious = seriousOf(x);
  if (serious.length) d.append(el("p", "flags serious", `Serious red flags: ${serious.join(" · ")}`));
  const minor = (Array.isArray(x.red_flags) ? x.red_flags : []).filter((f) => !serious.includes(f));
  if (minor.length) d.append(el("p", "flags", `Red flags: ${minor.join(" · ")}`));
  const facts = el("dl", "facts");
  const fact = (k, v) => facts.append(el("dt", "", k), el("dd", "", v));
  if (x.grad) {
    const g = x.grad;
    fact("Big buy", `${fmt(g.buy_pct)}% of supply${g.buy_sol ? ` · ${fmt(g.buy_sol, 2)} SOL` : ""}`);
    fact("Curve", `${fmt(g.progress_before, 1)}% → ${fmt(g.progress_after, 1)}%`);
    fact("Before it", `${fmt(g.age_days, 1)}${g.age_known ? "" : "+"} days old · ${fmt(g.quiet_trades, 0)} txs in 24h`);
    fact("Top 10 holders", `${fmt(g.top10_pct, 1)}% (curve left out)`);
  }
  if (!x.grad) fact("Dev buy", `${fmt(x.dev_pct)}% · ${fmt(x.dev_sol, 3)} SOL`);
  if (!x.grad) fact("Block 0", `${fmt(x.bundle_pct)}% · ${fmt(x.block0_buyers, 0)} wallets · ${fmt(x.bundle_sol)} SOL`);
  if (!x.grad && typeof x.early_buyers === "number") fact("Blocks 0–5", `${fmt(x.early_pct)}% · ${fmt(x.early_buyers, 0)} wallets · ${fmt(x.early_sol)} SOL`);
  if (!x.grad) fact("Jito", x.jito ? `yes · ${fmt(x.bundle_txs, 0)} txs · tip ${fmt(x.tip_sol, 4)}` : "no");
  d.append(facts);
  const more = el("div", "links");
  for (const [l, h] of [[PAD[padOf(x)][0], PAD[padOf(x)][1](x.mint)], ["Solscan", `https://solscan.io/token/${x.mint}`]]) more.append(a(l, h));
  const mint = el("button", "mint", x.mint);
  mint.type = "button";
  mint.title = "Copy contract address";
  mint.addEventListener("click", async (e) => {
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(x.mint);
      mint.classList.add("copied");
      setTimeout(() => mint.classList.remove("copied"), 1200);
    } catch {}
  });
  more.append(mint);
  d.append(more);
  return d;
}

function row(x) {
  const pct = earlyPct(x);
  const li = el("li", `row risk-${risk(pct)}`);
  li.dataset.mint = x.mint;
  if (seriousOf(x).length) li.classList.add("has-serious");

  const main = el("div", "row-main");
  main.tabIndex = 0;
  main.setAttribute("role", "button");
  main.setAttribute("aria-expanded", "false");

  const mid = el("div", "mid");
  const l1 = el("div", "l1");
  l1.append(el("span", "name", x.name || "unnamed"), el("span", "sym", x.symbol || ""));
  if (x.grade && x.grade !== "unrated") l1.append(el("span", `tag grade g-${x.grade.split("-")[0]}`, x.grade));
  if (seriousOf(x).length) l1.append(el("span", "tag sflag", "serious flags"));

  const l2 = el("div", "l2");
  const when = el("time", "when", ago(x.ts));
  when.dataset.ts = x.ts;
  when.title = new Date(x.ts).toLocaleString();
  l2.append(when);
  for (const [k, h, lab] of [["x", x.twitter, "X"], ["web", x.website, "Website"], ["tg", x.telegram, "Telegram"]]) {
    const n = icon(k, h, lab);
    if (n) l2.append(n);
  }
  l2.append(el("span", `tag pad p-${padOf(x).split(".")[0]}`, PAD[padOf(x)][0]));
  for (const lb of labelsOf(x)) l2.append(el("span", `tag type ${TYPE_CLASS[lb] || "t-clean"}`, lb));

  if (x.grad) mid.append(l1, l2, el("p", "brief pregrad", `Big buy ${fmt(x.grad.buy_pct)}% · curve ${fmt(x.grad.progress_before, 0)}% → ${fmt(x.grad.progress_after, 0)}% · ${fmt(x.grad.age_days, 0)}${x.grad.age_known ? "" : "+"}d quiet`), el("p", "brief", x.what_it_is || "No description."));
  else mid.append(l1, l2, el("p", "brief", x.what_it_is || "No description."));
  const serious = seriousOf(x);
  const minor = (Array.isArray(x.red_flags) ? x.red_flags : []).filter((f) => !serious.includes(f));
  if (serious.length || minor.length) {
    const fl = el("p", "rowflags");
    fl.title = [...serious, ...minor].join("\n");
    if (serious.length) fl.append(el("span", "s", `⚠ ${serious.join(" · ")}`));
    if (minor.length) fl.append(el("span", "m", `${serious.length ? " · " : "⚑ "}${minor.join(" · ")}`));
    mid.append(fl);
  }

  const right = el("div", "right");
  const b = el("div", "bundled");
  b.append(el("span", "pct", `${fmt(pct, 1)}%`), el("span", "lbl", x.grad ? "top 10" : "bundled"));
  b.title = x.grad ? "Share of supply held by the 10 biggest wallets (curve left out)" : "Share of supply bought by other wallets in blocks 0–5";
  const btns = el("div", "btns");
  for (const [l, h] of [["Axiom", `https://axiom.trade/meme/${x.mint}`], ["GMGN", `https://gmgn.ai/sol/token/${x.mint}`]]) {
    const n = a(l, h);
    n.className = "btn";
    btns.append(n);
  }
  right.append(b, btns);

  main.append(avatar(x), mid, right);
  li.append(main);

  const toggle = () => {
    const open = li.classList.toggle("open");
    main.setAttribute("aria-expanded", String(open));
    if (open && !li.querySelector(".details")) li.append(details(x));
  };
  main.addEventListener("click", (e) => { if (!e.target.closest("a")) toggle(); });
  main.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === main) { e.preventDefault(); toggle(); } });
  for (const link of main.querySelectorAll("a")) link.addEventListener("click", (e) => e.stopPropagation());
  return li;
}

function pctInput(id, dflt) {
  const v = parseFloat($(id).value);
  return Number.isFinite(v) ? Math.min(100, Math.max(0, v)) : dflt;
}

let hiddenSerious = 0;
function filtered() {
  const q = $("q").value.trim().toLowerCase();
  const built = $("f-built").value;
  const type = $("f-type").value;
  const pad = $("f-pad").value;
  const jito = $("f-jito").checked;
  const lo = pctInput("f-min", 0);
  const hi = pctInput("f-max", 100);
  hiddenSerious = 0;
  return alerts.filter((x) => {
    // only coins Claude graded high-end or solid; pre-graduation big buys show whatever the coin is
    if (!PASS_GRADES.has(x.grade) && !x.grad) return false;
    if (built && x.built_vs_promised !== built) return false;
    if (pad && padOf(x) !== pad) return false;
    if (type && type !== "flagged" && !labelsOf(x).includes(type)) return false;
    if (jito && !x.jito) return false;
    const p = earlyPct(x);
    if (p < lo || p > hi) return false;
    if (q && !`${x.name} ${x.symbol} ${x.what_it_is} ${x.category} ${x.mint}`.toLowerCase().includes(q)) return false;
    if (seriousOf(x).length) { hiddenSerious++; return false; } // impersonation, someone else's tweet or repo, etc.
    return true;
  });
}

function render(fresh = new Set()) {
  const feed = $("feed");
  const open = new Set([...feed.querySelectorAll("li.open")].map((n) => n.dataset.mint));
  const list = filtered();
  feed.replaceChildren(
    ...list.map((x) => {
      const r = row(x);
      if (fresh.has(x.mint)) r.classList.add("new");
      if (open.has(x.mint)) r.querySelector(".row-main").click();
      return r;
    })
  );
  $("count").textContent = `${list.length} shown` + (hiddenSerious ? ` · ${hiddenSerious} removed for serious red flags` : "");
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

for (const id of ["q", "f-built", "f-type", "f-pad", "f-jito", "f-min", "f-max"]) $(id).addEventListener("input", () => render());
document.addEventListener("visibilitychange", () => { if (!document.hidden) document.title = "Tech Launch Radar"; });
setInterval(() => document.querySelectorAll("time.when").forEach((t) => (t.textContent = ago(Number(t.dataset.ts)))), 5000);

load();
