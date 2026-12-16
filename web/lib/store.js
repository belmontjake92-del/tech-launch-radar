// Redis (Upstash, via the Vercel marketplace). Alerts live in one capped list, newest first.
import { Redis } from "@upstash/redis";

const url = process.env.KV_REST_API_URL || process.env.UPSTASH_REDIS_REST_URL;
const token = process.env.KV_REST_API_TOKEN || process.env.UPSTASH_REDIS_REST_TOKEN;

export const redis = url && token ? new Redis({ url, token }) : null;
export const MAX_ALERTS = 300;

export function requireStore(res) {
  if (redis) return true;
  res.status(503).json({ error: "storage not configured" });
  return false;
}
