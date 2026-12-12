from __future__ import annotations

import logging
from urllib.parse import parse_qs, urlparse

import httpx

from hunter.markets.base import MarketError

logger = logging.getLogger(__name__)


class MrktAuth:
    """Obtains a short-lived MRKT API token from Telegram Mini App initData."""

    def __init__(
        self,
        api_base: str,
        api_id: int = 0,
        api_hash: str = "",
        session_string: str = "",
        init_data: str = "",
        bot_username: str = "mrkt",
        bot_short_name: str = "app",
        proxy_url: str = "",
    ) -> None:
        self.api_base = api_base.rstrip("/")
        self.api_id = api_id
        self.api_hash = api_hash
        self.session_string = session_string
        self.init_data = init_data
        self.bot_username = bot_username
        self.bot_short_name = bot_short_name
        self.proxy_url = proxy_url

    async def refresh(self) -> str:
        if self.session_string:
            init_data = await self._fetch_init_data()
        elif self.init_data:
            init_data = self.init_data
        else:
            raise MarketError(
                "MRKT auth is not configured: set MRKT_AUTH_TOKEN, TELEGRAM_SESSION "
                "or MRKT_INIT_DATA"
            )
        return await self.exchange(init_data)

    async def exchange(self, init_data: str) -> str:
        if not init_data:
            raise MarketError("MRKT initData is empty")
        async with httpx.AsyncClient(timeout=30.0, proxy=self.proxy_url or None) as client:
            response = await client.post(
                f"{self.api_base}/auth",
                json={"data": init_data},
                headers={
                    "Origin": "https://cdn.tgmrkt.io",
                    "Referer": "https://cdn.tgmrkt.io/",
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/126.0.0.0 Safari/537.36"
                    ),
                },
            )
        if response.status_code >= 400:
            raise MarketError(
                f"MRKT auth failed: HTTP {response.status_code} {response.text[:200]}"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise MarketError("MRKT auth returned non-JSON response") from exc
        token = str(payload.get("token") or "")
        if not token:
            raise MarketError(f"MRKT auth token missing: {payload}")
        logger.info("MRKT auth token refreshed")
        return token

    async def _fetch_init_data(self) -> str:
        try:
            from pyrogram import Client
            from pyrogram.raw.functions.messages import RequestAppWebView
            from pyrogram.raw.types import InputBotAppShortName, InputUser
        except ImportError as exc:
            raise MarketError(
                "Для обновления токена MRKT установите extra: pip install -e '.[mrkt-auth]' "
                "и задайте TELEGRAM_API_ID/TELEGRAM_API_HASH/TELEGRAM_SESSION, "
                "либо обновите MRKT_AUTH_TOKEN вручную."
            ) from exc

        if not self.session_string:
            raise MarketError(
                "TELEGRAM_SESSION не задан. Создайте строковую сессию скриптом "
                "scripts/create_telegram_session.py или задайте MRKT_AUTH_TOKEN."
            )

        client = Client(
            "hunter_mrkt_auth",
            api_id=self.api_id or None,
            api_hash=self.api_hash or None,
            session_string=self.session_string,
            proxy=self._pyrogram_proxy(),
        )
        async with client:
            bot_entity = await client.get_users(self.bot_username)
            peer = await client.resolve_peer(self.bot_username)
            bot = InputUser(user_id=bot_entity.id, access_hash=bot_entity.raw.access_hash)
            bot_app = InputBotAppShortName(bot_id=bot, short_name=self.bot_short_name)
            web_view = await client.invoke(
                RequestAppWebView(
                    peer=peer,
                    app=bot_app,
                    platform="android",
                    write_allowed=True,
                )
            )
            url = str(web_view.url)
            parsed = urlparse(url)
            query = parse_qs(parsed.query)
            fragment = parse_qs(parsed.fragment)
            values = query.get("tgWebAppData") or fragment.get("tgWebAppData")
            if not values or not values[0]:
                raise MarketError("Telegram did not return tgWebAppData")
            return values[0]

    def _pyrogram_proxy(self) -> dict[str, object] | None:
        if not self.proxy_url:
            return None
        parsed = urlparse(self.proxy_url)
        if not parsed.hostname:
            return None
        scheme = (parsed.scheme or "socks5").lower()
        if scheme == "socks5h":
            scheme = "socks5"
        result: dict[str, object] = {
            "scheme": scheme,
            "hostname": parsed.hostname,
            "port": parsed.port or (1080 if scheme.startswith("socks") else 8080),
        }
        if parsed.username:
            result["username"] = parsed.username
        if parsed.password:
            result["password"] = parsed.password
        return result
