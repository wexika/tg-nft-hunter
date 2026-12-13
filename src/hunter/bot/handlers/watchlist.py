from __future__ import annotations

import html
from typing import cast

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from hunter.bot.catalog import collection_label
from hunter.bot.keyboards import main_menu
from hunter.db.engine import Database
from hunter.db.repo import delete_rule, rules_for_user, set_rule_active
from hunter.db.tables import WatchRule

router = Router(name="watchlist")

_MARKET_LABEL = {"any": "Обе", "fragment": "Fragment", "mrkt": "MRKT"}


def _rule_text(rule: WatchRule) -> str:
    collections = (
        ", ".join(collection_label(str(item)) for item in (rule.collections or []))
        or "все коллекции"
    )
    traits = []
    if rule.models:
        traits.append("модели: " + ", ".join(rule.models))
    if rule.backdrops:
        traits.append("фоны: " + ", ".join(rule.backdrops))
    if rule.symbols:
        traits.append("символы: " + ", ".join(rule.symbols))
    lines = [
        f"<b>#{rule.id} {html.escape(rule.name)}</b>",
        f"Площадка: {_MARKET_LABEL.get(rule.marketplace, rule.marketplace)}",
        f"Коллекции: {html.escape(collections)}",
    ]
    if traits:
        lines.append(html.escape(" · ".join(traits)))
    if rule.max_price:
        lines.append(f"Макс. цена: {rule.max_price:g} TON")
    lines.append(f"Скидка от флора: {rule.min_discount * 100:.0f}%")
    if rule.min_rarity_score:
        lines.append(f"Мин. редкость: {rule.min_rarity_score:g}")
    lines.append("Статус: " + ("включён" if rule.is_active else "выключен"))
    return "\n".join(lines)


async def _render(message: Message, db: Database, user_id: int) -> None:
    async with db.session() as session:
        rules = await rules_for_user(session, user_id)
    if not rules:
        await message.answer("У вас пока нет фильтров. Нажмите «Фильтр», чтобы создать первый.")
        return
    await message.answer(f"<b>Ваши фильтры</b>: {len(rules)}")
    for rule in rules[:8]:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="Выключить" if rule.is_active else "Включить",
                        callback_data=f"rule:{'off' if rule.is_active else 'on'}:{rule.id}",
                    ),
                    InlineKeyboardButton(text="Удалить", callback_data=f"rule:del:{rule.id}"),
                ]
            ]
        )
        await message.answer(_rule_text(rule), reply_markup=keyboard)


@router.message(F.text == "Мои фильтры")
async def list_rules(message: Message, db: Database, user) -> None:
    await _render(message, db, user.id)


@router.callback_query(F.data == "menu:rules")
async def callback_rules(callback: CallbackQuery, db: Database, user) -> None:
    await _render(cast(Message, callback.message), db, user.id)
    await callback.answer()


@router.callback_query(F.data.startswith("rule:off:"))
async def disable_rule(callback: CallbackQuery, db: Database, user, is_admin: bool) -> None:
    rule_id = int((callback.data or "").split(":")[-1])
    async with db.session() as session:
        await set_rule_active(session, user.id, rule_id, False)
    await callback.answer("Фильтр выключен")
    await cast(Message, callback.message).answer(
        "Фильтр выключен.", reply_markup=main_menu(is_admin)
    )


@router.callback_query(F.data.startswith("rule:on:"))
async def enable_rule(callback: CallbackQuery, db: Database, user, is_admin: bool) -> None:
    rule_id = int((callback.data or "").split(":")[-1])
    async with db.session() as session:
        await set_rule_active(session, user.id, rule_id, True)
    await callback.answer("Фильтр включён")
    await cast(Message, callback.message).answer(
        "Фильтр включён.", reply_markup=main_menu(is_admin)
    )


@router.callback_query(F.data.startswith("rule:del:"))
async def confirm_delete(callback: CallbackQuery) -> None:
    rule_id = int((callback.data or "").split(":")[-1])
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Да, удалить", callback_data=f"rule:yes:{rule_id}"),
                InlineKeyboardButton(text="Отмена", callback_data="rule:no"),
            ]
        ]
    )
    await cast(Message, callback.message).answer(
        f"Удалить фильтр #{rule_id}?", reply_markup=keyboard
    )
    await callback.answer()


@router.callback_query(F.data.startswith("rule:yes:"))
async def delete_confirmed(callback: CallbackQuery, db: Database, user, is_admin: bool) -> None:
    rule_id = int((callback.data or "").split(":")[-1])
    async with db.session() as session:
        removed = await delete_rule(session, user.id, rule_id)
    await callback.answer("Удалено" if removed else "Фильтр не найден")
    await cast(Message, callback.message).answer(
        "Фильтр удалён." if removed else "Фильтр не найден.",
        reply_markup=main_menu(is_admin),
    )


@router.callback_query(F.data == "rule:no")
async def delete_cancelled(callback: CallbackQuery) -> None:
    await callback.answer("Отменено")
