"""Create a Pyrogram StringSession for MRKT token refresh.

Requires: pip install -e '.[mrkt-auth]'
Usage:
    TELEGRAM_API_ID=123 TELEGRAM_API_HASH=... python scripts/create_telegram_session.py
"""

from __future__ import annotations

import asyncio
import os
import sys


async def main() -> None:
    api_id = int(os.getenv("TELEGRAM_API_ID", "0") or 0)
    api_hash = os.getenv("TELEGRAM_API_HASH", "")
    if not api_id or not api_hash:
        print("Set TELEGRAM_API_ID and TELEGRAM_API_HASH (https://my.telegram.org/auth)")
        raise SystemExit(1)
    try:
        from pyrogram import Client
    except ImportError:
        print("Pyrogram is not installed: pip install -e '.[mrkt-auth]'")
        raise SystemExit(1) from None

    async with Client("hunter_session", api_id=api_id, api_hash=api_hash) as app:
        session = app.export_session_string()
        print("\nTELEGRAM_SESSION (keep secret):\n")
        print(session)
        print("\nAdd it to .env and never commit it.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
