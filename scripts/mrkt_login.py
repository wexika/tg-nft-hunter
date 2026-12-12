"""Refresh an MRKT API token.

Requires TELEGRAM_API_ID, TELEGRAM_API_HASH and TELEGRAM_SESSION
(or MRKT_INIT_DATA for a one-off exchange).
"""

from __future__ import annotations

import asyncio
import sys

from hunter.config import get_settings
from hunter.markets.mrkt_auth import MrktAuth


async def main() -> None:
    settings = get_settings()
    auth = MrktAuth(
        api_base=settings.mrkt_api_base,
        api_id=settings.telegram_api_id,
        api_hash=settings.telegram_api_hash,
        session_string=settings.telegram_session,
        init_data=settings.mrkt_init_data,
        proxy_url=settings.proxy_url,
    )
    token = await auth.refresh()
    print("MRKT_AUTH_TOKEN (keep secret):\n")
    print(token)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
