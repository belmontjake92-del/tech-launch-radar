// Password login for viewers (signed, http-only cookie) and a bearer secret for the bot.
import crypto from "node:crypto";

const COOKIE = "tlr_session";
const DAYS = 30;

function sha(s) {
  return crypto.createHash("sha256").update(String(s)).digest();
}

// constant-time compare of any two strings (hashing first makes lengths equal)
export function safeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || !a || !b) return false;
  return crypto.timingSafeEqual(sha(a), sha(b));
}

function sign(payload) {
  const secret = process.env.SESSION_SECRET;
  if (!secret || secret.length < 32) throw new Error("SESSION_SECRET missing or too short");
  return crypto.createHmac("sha256", secret).update(payload).digest("base64url");
}

export function sessionCookie() {
  const exp = Date.now() + DAYS * 864e5;
  const value = `${exp}.${sign(String(exp))}`;
  return `${COOKIE}=${value}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=${DAYS * 86400}`;
}

export function clearCookie() {
  return `${COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0`;
}

export function isViewer(req) {
  const raw = req.headers.cookie || "";
  const m = raw.match(new RegExp(`(?:^|;\\s*)${COOKIE}=([^;]+)`));
  if (!m) return false;
  const [exp, mac] = m[1].split(".");
  if (!exp || !mac || !/^\d+$/.test(exp) || Number(exp) < Date.now()) return false;
  try {
    return safeEqual(mac, sign(exp));
  } catch {
    return false;
  }
}

export function isBot(req) {
  const h = req.headers.authorization || "";
  const secret = process.env.INGEST_SECRET;
  if (!secret || secret.length < 32 || !h.startsWith("Bearer ")) return false;
  return safeEqual(h.slice(7), secret);
}

export function clientIp(req) {
  return String(req.headers["x-real-ip"] || req.headers["x-forwarded-for"] || "unknown").split(",")[0].trim();
}
