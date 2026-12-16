import { safeEqual, sessionCookie, clientIp } from "../lib/auth.js";
import { redis } from "../lib/store.js";

const MAX_TRIES = 8; // per IP per 15 minutes

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "POST") return res.status(405).json({ error: "method not allowed" });
  const pw = process.env.VIEW_PASSWORD;
  if (!pw || pw.length < 12) return res.status(503).json({ error: "login not configured" });

  if (redis) {
    const key = `login:${clientIp(req)}`;
    const n = await redis.incr(key);
    if (n === 1) await redis.expire(key, 900);
    if (n > MAX_TRIES) return res.status(429).json({ error: "too many attempts, wait 15 minutes" });
  }

  const given = req.body && typeof req.body.password === "string" ? req.body.password : "";
  if (!safeEqual(given, pw)) return res.status(401).json({ error: "wrong password" });
  res.setHeader("Set-Cookie", sessionCookie());
  return res.status(200).json({ ok: true });
}
