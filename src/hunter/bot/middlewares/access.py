from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from hunter.config import Settings
from hunter.db.engine import Database
from hunter.db.repo import access_is_active, get_or_create_user

_ALLOWED_PREFIXES = ("/start", "/help", "/buy", "/key")


class AccessMiddleware(BaseMiddleware):
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        data["db"] = self.db
        data["settings"] = self.settings

        tg_user = getattr(event, "from_user", None)
        if tg_user is None:
            return await handler(event, data)

        async with self.db.session() as session:
            user = await get_or_create_user(
                session,
                telegram_id=tg_user.id,
                username=tg_user.username,
                first_name=tg_user.first_name,
                is_admin=tg_user.id in self.settings.admin_id_set,
            )
            is_admin = user.is_admin or tg_user.id in self.settings.admin_id_set
            active = access_is_active(user) or is_admin

        data.update(
            {
                "user": user,
                "active": active,
                "is_admin": is_admin,
            }
        )

        if not active:
            if isinstance(event, Message):
                text = (event.text or "").strip()
                if (
                    text.startswith(_ALLOWED_PREFIXES)
                    or text.upper().startswith("HUNT-")
                    or text in {"Подписка", "Помощь"}
                ):
                    return await handler(event, data)
                await event.answer(
                    "Доступ не активен.\n\n"
                    "Введите ключ доступа командой:\n"
                    "<code>/key HUNT-XXXX-XXXX-XXXX</code>\n\n"
                    "Купить доступ можно на FunPay."
                )
                return None
            if isinstance(event, CallbackQuery):
                if event.data and event.data.startswith(("sub:", "menu:buy")):
                    return await handler(event, data)
                await event.answer("Сначала активируйте ключ доступа", show_alert=True)
                return None

        return await handler(event, data)
