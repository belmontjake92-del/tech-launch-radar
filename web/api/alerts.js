import { isViewer } from "../lib/auth.js";
import { store, requireStore } from "../lib/store.js";

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "GET") return res.status(405).json({ error: "method not allowed" });
  if (!isViewer(req)) return res.status(401).json({ error: "login required" });
  if (!requireStore(res)) return;
  try {
    const [alerts, heartbeat] = await Promise.all([store.alerts(), store.heartbeat()]);
    return res.status(200).json({ alerts, heartbeat, now: Date.now() });
  } catch (e) {
    console.error("storage:", e.message);
    return res.status(502).json({ error: "storage error" });
  }
}
