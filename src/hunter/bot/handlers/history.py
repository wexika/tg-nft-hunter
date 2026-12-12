from __future__ import annotations

import html
from datetime import UTC
from typing import cast

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from hunter.db.engine import Database
from hunter.db.repo import last_alerts_with_listings
from hunter.services.alerts import fmt_ton

router = Router(name="history")


async def _render(message: Message, db: Database, user_id: int) -> None:
    async with db.session() as session:
        rows = await last_alerts_with_listings(session, user_id, limit=10)
    if not rows:
        await message.answer("Пока нет отправленных находок.")
        return
    await message.answer("<b>Последние находки</b>")
    for alert, listing in rows:
        sent = alert.sent_at
        if sent.tzinfo is None:
            sent = sent.replace(tzinfo=UTC)
        text = (
            f"<b>{html.escape(listing.title or listing.collection)}</b>\n"
            f"{listing.marketplace.upper()} · {fmt_ton(listing.price_ton)} TON · "
            f"скидка {alert.discount * 100:.1f}%\n"
            f"{sent.strftime('%d.%m %H:%M')}"
        )
        keyboard = None
        if listing.url:
            keyboard = InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Открыть лот", url=listing.url)]]
            )
        await message.answer(text, reply_markup=keyboard)


@router.message(F.text == "Находки")
async def show_history(message: Message, db: Database, user) -> None:
    await _render(message, db, user.id)


@router.callback_query(F.data == "menu:alerts")
async def callback_history(callback: CallbackQuery, db: Database, user) -> None:
    await _render(cast(Message, callback.message), db, user.id)
    await callback.answer()
