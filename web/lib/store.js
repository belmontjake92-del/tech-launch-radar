// Supabase (Postgres) through its REST API, using the secret key. This key bypasses row level
// security, so it lives only in Vercel's server-side env vars and is never sent to the browser.
const url = (process.env.SUPABASE_URL || "").replace(/\/+$/, "");
const key = process.env.SUPABASE_SECRET_KEY || process.env.SUPABASE_SERVICE_ROLE_KEY || "";

export const MAX_ALERTS = 300;
const HEARTBEAT_TTL_MS = 15 * 60 * 1000;

export const store = url.startsWith("https://") && key ? makeStore() : null;

export function requireStore(res) {
  if (store) return true;
  res.status(503).json({ error: "storage not configured" });
  return false;
}

function makeStore() {
  // New-style keys (sb_secret_...) go in the apikey header only; legacy service_role JWTs also as Bearer.
  const headers = { apikey: key, "Content-Type": "application/json" };
  if (!key.startsWith("sb_")) headers.Authorization = `Bearer ${key}`;

  async function call(path, init = {}) {
    const r = await fetch(`${url}/rest/v1/${path}`, { ...init, headers: { ...headers, ...(init.headers || {}) } });
    if (!r.ok) throw new Error(`supabase ${r.status} on ${path.split("?")[0]}`); // body not logged: it can echo request data
    return r.status === 204 ? null : r.json();
  }
  const rpc = (fn, args) => call(`rpc/${fn}`, { method: "POST", body: JSON.stringify(args) });

  return {
    addAlert: (alert) => rpc("ingest_alert", { p: alert }),
    setHeartbeat: (hb) => rpc("set_heartbeat", { p: hb }),
    loginHit: (ip) => rpc("login_hit", { p_ip: ip }),
    async alerts() {
      const rows = await call(`alerts?select=data&order=ts.desc&limit=${MAX_ALERTS}`);
      return rows.map((r) => r.data);
    },
    async heartbeat() {
      const rows = await call("heartbeat?select=data,updated_at&id=eq.1");
      const row = rows[0];
      if (!row || Date.now() - Date.parse(row.updated_at) > HEARTBEAT_TTL_MS) return null;
      return row.data;
    },
  };
}
