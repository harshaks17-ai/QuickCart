"""Create .env from .env.example with a fresh random SECRET_KEY (safe to re-run)."""
from __future__ import annotations

import re
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env"
EXAMPLE = ROOT / ".env.example"


def main() -> None:
    if ENV.exists():
        print(".env already exists, leaving it untouched")
        return
    if not EXAMPLE.exists():
        raise SystemExit(".env.example is missing")

    text = EXAMPLE.read_text(encoding="utf-8")
    secret = secrets.token_urlsafe(48)
    text = re.sub(r"^SECRET_KEY=.*$", f"SECRET_KEY={secret}", text, flags=re.M)
    ENV.write_text(text, encoding="utf-8")
    print(f".env created with a fresh SECRET_KEY ({len(secret)} chars)")


if __name__ == "__main__":
    main()