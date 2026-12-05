"""Fetch explicitly configured public MTProto lists; fetched content is never executed."""
from __future__ import annotations
import ipaddress
import re
from urllib.parse import parse_qs, urlparse
import httpx

# Public GitHub feeds containing Telegram MTProto links (not SOCKS lists or
# redirect stubs). Keep these as explicit HTTPS raw-content URLs.
DEFAULT_SOURCES = [
    "https://raw.githubusercontent.com/ALIILAPRO/MTProtoProxy/main/mtproto.txt",
    "https://raw.githubusercontent.com/Kira00011/MTProto/main/all_proxies.txt",
    "https://raw.githubusercontent.com/SoliSpirit/mtproto/master/all_proxies.txt",
]
ALLOWED_HOSTS = {"raw.githubusercontent.com", "github.com"}

async def fetch_source(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise ValueError("Source must be HTTPS on an approved GitHub host")
    async with httpx.AsyncClient(timeout=15, follow_redirects=False, headers={"User-Agent": "ProxyBot/1.0"}) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.text[:2_000_000]

def _valid_host(host: str) -> bool:
    if not host or len(host) > 253 or any(c.isspace() for c in host):
        return False
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_global
    except ValueError:
        try:
            ascii_host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return False
        return bool(re.fullmatch(r"(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\\.)*[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", ascii_host))

def parse_mtproto(text: str, source: str = "public") -> list[dict]:
    found, seen = [], set()
    for match in re.findall(r"(?:tg://proxy\\?[^\\s\\\"'<>]+|https://t\\.me/proxy\\?[^\\s\\\"'<>]+)", text):
        candidate = match.rstrip(".,;)]}")
        try:
            q = parse_qs(urlparse(candidate).query, strict_parsing=True)
            server, port, secret = q["server"][0], int(q["port"][0]), q["secret"][0]
            if not _valid_host(server) or not 1 <= port <= 65535:
                continue
            # Telegram MTProxy secrets: hex, commonly 16 bytes; ee-prefixed secrets may include domain data.
            normal = re.fullmatch(r"[0-9a-fA-F]{32}", secret)
            randomized = re.fullmatch(r"dd[0-9a-fA-F]{32}", secret, re.IGNORECASE)
            fake_tls = re.fullmatch(r"ee[0-9a-fA-F]{32}[a-zA-Z0-9.-]{1,253}", secret, re.IGNORECASE)
            if not (normal or randomized or fake_tls):
                continue
            key = (server.lower(), port, secret.lower())
            if key not in seen:
                seen.add(key)
                found.append({"server": server, "port": port, "secret": secret.lower(), "source": source[:500]})
        except (KeyError, ValueError, IndexError):
            continue
    return found
