"""Live MRKT smoke test: auth, search and price verification.

Usage:
    PYTHONPATH=src python scripts/smoke_mrkt.py --collection plushpepe
    PYTHONPATH=src python scripts/smoke_mrkt.py --collection "Plush Pepe" --limit 5

Credentials (one of):
    MRKT_AUTH_TOKEN
    MRKT_INIT_DATA
    TELEGRAM_API_ID + TELEGRAM_API_HASH + TELEGRAM_SESSION
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from hunter.config import get_settings
from hunter.domain import MarketQuery
from hunter.markets.base import MarketError
from hunter.markets.mrkt import MrktClient
from hunter.markets.mrkt_auth import MrktAuth


async def main() -> int:
    parser = argparse.ArgumentParser(description="Live MRKT search smoke test")
    parser.add_argument(
        "--collection",
        default="plushpepe",
        help="Collection slug or MRKT display name",
    )
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()

    settings = get_settings()
    if not any(
        (
            settings.mrkt_auth_token,
            settings.mrkt_init_data,
            settings.telegram_session,
        )
    ):
        print(
            "MRKT credentials are missing. Set MRKT_AUTH_TOKEN, MRKT_INIT_DATA "
            "or TELEGRAM_SESSION (+ TELEGRAM_API_ID/HASH).",
            file=sys.stderr,
        )
        return 2

    auth = MrktAuth(
        api_base=settings.mrkt_api_base,
        api_id=settings.telegram_api_id,
        api_hash=settings.telegram_api_hash,
        session_string=settings.telegram_session,
        init_data=settings.mrkt_init_data,
        proxy_url=settings.proxy_url,
    )
    client = MrktClient(
        api_base=settings.mrkt_api_base,
        token=settings.mrkt_auth_token,
        auth=auth,
        proxy_url=settings.proxy_url,
    )
    try:
        query = MarketQuery(
            collections=[args.collection] if args.collection else [],
            limit=max(1, args.limit),
        )
        listings = await client.search(query)
        print(f"listings: {len(listings)}")
        for item in listings[:5]:
            print(
                f"{item.external_id} | {item.collection} #{item.number} | "
                f"{item.price_ton} TON | {item.url}"
            )
        if listings:
            verified = await client.verify(listings[0])
            print(
                "verified first:",
                verified.external_id,
                f"{verified.price_ton} TON",
                f"verified={verified.price_verified}",
                f"available={verified.sale_available}",
            )
        return 0
    except MarketError as exc:
        print(f"MRKT smoke failed: {exc}", file=sys.stderr)
        return 1
    finally:
        await client.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
