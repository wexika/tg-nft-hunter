from __future__ import annotations

import html
from datetime import UTC, datetime
from typing import cast

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from hunter.bot.keyboards import main_menu
from hunter.db.engine import Database
from hunter.db.repo import access_days_left, access_is_active, get_or_create_user
from hunter.services.subscriptions import activate_key

router = Router(name="start")


def _expiry_text(expiry: datetime | None) -> str:
    if expiry is None:
        return "не активен"
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    return expiry.strftime("%d.%m.%Y %H:%M UTC")


def _welcome(active: bool, is_admin: bool, expiry: datetime | None = None) -> str:
    lines = [
        "<b>Telegram NFT Hunter</b>",
        "Поиск дешёвых и редких Telegram-подарков на Fragment и MRKT.",
        "",
    ]
    if is_admin:
        lines.append("Доступ: <b>администратор</b>")
        lines.append("Выберите действие в меню ниже.")
    elif active:
        lines.append(f"Доступ: <b>активен</b> до {_expiry_text(expiry)}")
        lines.append("Выберите действие в меню ниже.")
    else:
        lines.append("Доступ не активен.")
        lines.append("Введите ключ: <code>/key HUNT-XXXX-XXXX-XXXX</code>")
    if is_admin:
        lines.append("")
        lines.append("Вы администратор: доступна кнопка «Админ-панель».")
    return "\n".join(lines)


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    user,
    active: bool,
    is_admin: bool,
    state: FSMContext,
) -> None:
    await state.clear()
    await message.answer(
        _welcome(active, is_admin, user.access_expires_at),
        reply_markup=main_menu(is_admin),
    )


@router.message(Command("help"))
@router.message(F.text == "Помощь")
async def cmd_help(message: Message) -> None:
    await message.answer(
        "<b>Как это работает</b>\n\n"
        "1. Активируйте ключ: <code>/key HUNT-XXXX-XXXX-XXXX</code>\n"
        "2. Нажмите «Фильтр», выберите NFT кнопкой, затем модели, фон, символ, цену и скидку.\n"
        "3. Бот будет присылать лоты, которые дешевле флора на заданный процент.\n\n"
        "Команды:\n"
        "/start — меню\n"
        "/key КЛЮЧ — активировать доступ\n"
        "/help — помощь\n\n"
        "Покупка вручную по кнопке в алерте. Автопокупки нет."
    )


@router.message(Command("key"))
async def cmd_key(message: Message, db: Database, user) -> None:
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Отправьте ключ в формате <code>/key HUNT-XXXX-XXXX-XXXX</code>")
        return
    await _activate(message, db, user, parts[1].strip())


@router.message(F.text.regexp(r"(?i)^HUNT-[A-Z0-9-]{8,}$"))
async def text_key(message: Message, db: Database, user) -> None:
    await _activate(message, db, user, (message.text or "").strip())


async def _activate(message: Message, db: Database, user, key: str) -> None:
    async with db.session() as session:
        fresh = await get_or_create_user(
            session, user.id, user.username, user.first_name, user.is_admin
        )
        try:
            row = await activate_key(session, fresh, key)
        except ValueError as exc:
            await message.answer(f"Не удалось активировать ключ: {html.escape(str(exc))}")
            return
        expiry = fresh.access_expires_at
        days = access_days_left(fresh)
    await message.answer(
        f"Ключ активирован.\n"
        f"План: <b>{html.escape(row.plan)}</b>\n"
        f"Доступ до: <b>{_expiry_text(expiry)}</b>\n"
        f"Осталось дней: <b>{days}</b>",
        reply_markup=main_menu(user.is_admin),
    )


@router.message(Command("buy"))
@router.message(F.text == "Подписка")
async def cmd_buy(message: Message, settings, user) -> None:
    keyboard = None
    if settings.funpay_url:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Открыть FunPay", url=settings.funpay_url)]]
        )
    if access_is_active(user):
        text = (
            f"Подписка активна до <b>{_expiry_text(user.access_expires_at)}</b>.\n"
            f"Осталось дней: <b>{access_days_left(user)}</b>."
        )
    else:
        text = "Подписка не активна. Купите ключ на FunPay и активируйте его в боте."
    if settings.support_contact:
        text += f"\nПоддержка: {html.escape(settings.support_contact)}"
    await message.answer(text, reply_markup=keyboard)


@router.callback_query(F.data == "menu:buy")
async def callback_buy(callback: CallbackQuery, settings) -> None:
    if settings.funpay_url:
        await cast(Message, callback.message).answer(
            "Купить доступ на FunPay:",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="Открыть FunPay", url=settings.funpay_url)]
                ]
            ),
        )
    else:
        await cast(Message, callback.message).answer("Ссылка на FunPay пока не настроена.")
    await callback.answer()
