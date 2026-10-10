"""Download real brand marks for the supermarket cards.

Wikimedia blocks this network (HTTP 429 bot protection), so we use Google's favicon
service which renders each brand's own site icon at 256px. Files are saved once into
web/logos/ and served locally afterwards, so the app never calls out at runtime.

If a download fails the store keeps its generated emblem.
"""
from __future__ import annotations

import sys
import urllib.error
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "web" / "logos"
OUT.mkdir(parents=True, exist_ok=True)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

BRANDS = {
    "DM": "dmart.in",
    "BB": "bigbazaar.com",
    "RS": "reliancsmart.in",
    "SB": "starbazaar.com",
    "MR": "moreretail.in",
    "NG": "nilgiris.co.in",
    "MT": "metrocashandcarry.com",
    "RD": "reliancedigital.in",
    "ZU": "zudio.com",
    "SP": "spencersretail.com",
    "VJ": "vijetha.in",
    "HF": "heritagefresh.in",
}

SOURCES = [
    "https://www.google.com/s2/favicons?domain={domain}&sz=256",
    "https://icons.duckduckgo.com/ip3/{domain}.ico",
    "https://favicon.com/ajax/larges/{domain}",
]


def fetch(url: str) -> bytes | None:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/*"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = resp.read()
            if len(data) < 300:
                return None
            return data
    except Exception:
        return None


def looks_like_placeholder(data: bytes) -> bool:
    """Google returns a grey globe when it has no icon for a domain."""
    if data[:3] == b"\xff\xd8\xff":
        return False
    return len(data) < 1500 and b"default" in data[:400].lower()


def main() -> int:
    ok, failed = [], []
    for code, domain in BRANDS.items():
        saved = False
        for template in SOURCES:
            data = fetch(template.format(domain=domain))
            if not data:
                continue
            if looks_like_placeholder(data):
                continue
            ext = "png" if data[:4] == b"\x89PNG" else "jpg" if data[:3] == b"\xff\xd8\xff" else "ico" if data[:4] == b"\x00\x00\x01\x00" else "bin"
            path = OUT / f"{code}.{ext}"
            path.write_bytes(data)
            ok.append((code, domain, path.name, len(data)))
            saved = True
            break
        if not saved:
            failed.append((code, domain))

    print(f"saved {len(ok)} of {len(BRANDS)} brand marks into {OUT}")
    for code, domain, name, size in ok:
        print(f"  {code:<3} {domain:<26} -> {name} ({size} bytes)")
    if failed:
        print("no mark found for:", ", ".join(f"{c} ({d})" for c, d in failed))
    return 0


if __name__ == "__main__":
    sys.exit(main())