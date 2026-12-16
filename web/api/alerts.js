import { isViewer } from "../lib/auth.js";
import { redis, requireStore, MAX_ALERTS } from "../lib/store.js";

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "GET") return res.status(405).json({ error: "method not allowed" });
  if (!isViewer(req)) return res.status(401).json({ error: "login required" });
  if (!requireStore(res)) return;
  const [alerts, heartbeat] = await Promise.all([redis.lrange("alerts", 0, MAX_ALERTS - 1), redis.get("heartbeat")]);
  return res.status(200).json({ alerts, heartbeat: heartbeat || null, now: Date.now() });
}
