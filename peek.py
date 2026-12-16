"""Small, bounded look at a coin's own website and GitHub repo, for the Claude check.

Every URL comes from whoever launched the coin, so: http(s) only, public IPs only (checked for every hop),
no cookies or credentials, short timeouts, at most 400 KB read, and only text goes back to the model.
"""
import html
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

MAX_BYTES = 400_000
TIMEOUT = 6
UA = {"User-Agent": "Mozilla/5.0 (tech-launch-radar)", "Accept": "text/html,application/json;q=0.9,*/*;q=0.5"}


def _public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            return False
    return bool(infos)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _get(url: str, hops: int = 3):
    """GET with manual redirects so every hop's host is checked. Returns (final_url, bytes, content_type) or None."""
    for _ in range(hops + 1):
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
            return None
        if u.port not in (None, 80, 443) or not _public_host(u.hostname):
            return None
        try:
            r = _opener.open(urllib.request.Request(url, headers=UA), timeout=TIMEOUT)
            return url, r.read(MAX_BYTES), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                url = urllib.parse.urljoin(url, e.headers["Location"])
                continue
            return None
        except Exception:
            return None
    return None


def _text(raw: bytes) -> dict:
    s = raw.decode("utf-8", "replace")
    title = re.search(r"<title[^>]*>(.*?)</title>", s, re.I | re.S)
    desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', s, re.I)
    body = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", s)
    body = html.unescape(re.sub(r"<[^>]+>", " ", body))
    body = " ".join(body.split())
    return {"title": html.unescape(title.group(1)).strip()[:150] if title else "",
            "meta_description": html.unescape(desc.group(1)).strip()[:300] if desc else "",
            "text": body[:2500]}


def site_snapshot(url: str) -> dict | None:
    got = _get(url)
    if not got:
        return None
    final, raw, ctype = got
    if "html" not in ctype.lower() and not raw.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
        return None
    out = _text(raw)
    out["final_url"] = final[:200]
    out["looks_like_spa"] = len(out["text"]) < 200  # JS-only sites show little text; not a red flag by itself
    return out


_REPO = re.compile(r"github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", re.I)


def github_info(text: str) -> dict | None:
    m = _REPO.search(text or "")
    if not m:
        return None
    owner, repo = m.group(1), m.group(2).removesuffix(".git")
    got = _get(f"https://api.github.com/repos/{owner}/{repo}")
    if not got:
        return {"repo": f"{owner}/{repo}", "found": False}
    try:
        j = json.loads(got[1])
    except ValueError:
        return None
    return {"repo": f"{owner}/{repo}", "found": True, "description": (j.get("description") or "")[:300],
            "stars": j.get("stargazers_count"), "forks": j.get("forks_count"), "is_fork": j.get("fork"),
            "created_at": j.get("created_at"), "pushed_at": j.get("pushed_at"), "language": j.get("language"),
            "owner_type": (j.get("owner") or {}).get("type")}
