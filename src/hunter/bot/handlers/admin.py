from __future__ import annotations

import html
from datetime import UTC, datetime
from typing import cast

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from hunter.bot.keyboards import admin_keys_menu, admin_menu
from hunter.bot.states import AdminFlow
from hunter.db.engine import Database
from hunter.db.repo import (
    access_days_left,
    access_is_active,
    admin_stats,
    all_active_user_ids,
)
from hunter.services.subscriptions import (
    create_access_key,
    extend_user,
    list_keys,
    list_users,
    revoke_key,
    revoke_user,
)

router = Router(name="admin")


class IsAdmin(BaseFilter):
    async def __call__(self, event, is_admin: bool = False) -> bool:
        return is_admin


def _date(value: datetime | None) -> str:
    if value is None:
        return "—"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.strftime("%d.%m.%Y %H:%M")


def _key_status(row) -> str:
    if row.revoked:
        return "отозван"
    if row.activated_at:
        return "использован"
    return "активен"


async def _stats_text(db: Database) -> str:
    async with db.session() as session:
        stats = await admin_stats(session)
    return (
        "<b>Статистика</b>\n"
        f"Пользователей: <b>{stats['users']}</b>\n"
        f"Активных подписок: <b>{stats['active_users']}</b>\n"
        f"Ключей всего: <b>{stats['keys_total']}</b>\n"
        f"Ключей не активировано: <b>{stats['keys_active']}</b>\n"
        f"Активных фильтров: <b>{stats['rules']}</b>\n"
        f"Отправлено алертов: <b>{stats['alerts']}</b>"
    )


@router.message(Command("admin"), IsAdmin())
@router.message(F.text == "Админ-панель", IsAdmin())
async def open_admin(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        await _stats_text(db),
        reply_markup=admin_menu(),
    )


@router.callback_query(F.data == "admin:back", IsAdmin())
async def admin_back(callback: CallbackQuery, db: Database) -> None:
    await cast(Message, callback.message).answer(await _stats_text(db), reply_markup=admin_menu())
    await callback.answer()


@router.callback_query(F.data == "admin:stats", IsAdmin())
async def admin_stats_cb(callback: CallbackQuery, db: Database) -> None:
    await cast(Message, callback.message).answer(await _stats_text(db), reply_markup=admin_menu())
    await callback.answer()


@router.callback_query(F.data == "admin:keys", IsAdmin())
async def admin_keys(callback: CallbackQuery, db: Database) -> None:
    async with db.session() as session:
        keys = await list_keys(session, limit=15)
    lines = ["<b>Последние ключи</b>"]
    if not keys:
        lines.append("Ключей пока нет.")
    for row in keys:
        lines.append(
            f"#{row.id} <code>****-{html.escape(row.key_hint)}</code> · "
            f"{row.plan} · {row.duration_days}д · {_key_status(row)}"
        )
        if row.activated_by:
            lines.append(f"  активировал: <code>{row.activated_by}</code>")
    lines.append("")
    lines.append("Создайте новый ключ кнопками ниже. Ключ показывается один раз.")
    keyboard = admin_keys_menu()
    revoke_buttons = [
        [
            InlineKeyboardButton(
                text=f"Отозвать #{row.id}",
                callback_data=f"admin:kr:{row.id}",
            )
        ]
        for row in keys
        if not row.revoked and not row.activated_at
    ]
    if revoke_buttons:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=revoke_buttons + list(keyboard.inline_keyboard)
        )
    await cast(Message, callback.message).answer("\n".join(lines), reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:key:gen:"), IsAdmin())
async def admin_generate_key(callback: CallbackQuery, db: Database) -> None:
    try:
        days = int((callback.data or "").split(":")[-1])
    except ValueError:
        days = 30
    async with db.session() as session:
        key, row = await create_access_key(
            session,
            plan="standard",
            duration_days=days,
            created_by=callback.from_user.id,
            note=f"admin panel {days}d",
        )
    await cast(Message, callback.message).answer(
        f"Ключ создан на <b>{days}</b> дней (ID #{row.id}):\n\n"
        f"<code>{html.escape(key)}</code>\n\n"
        "Скопируйте его и отправьте покупателю. Повторно ключ не показывается.",
    )
    await callback.answer("Ключ создан")


@router.callback_query(F.data.startswith("admin:kr:"), IsAdmin())
async def admin_revoke_key(callback: CallbackQuery, db: Database) -> None:
    key_id = int((callback.data or "").split(":")[-1])
    async with db.session() as session:
        removed = await revoke_key(session, key_id)
    await callback.answer("Ключ отозван" if removed else "Ключ не найден")
    if removed:
        await cast(Message, callback.message).answer(f"Ключ #{key_id} отозван.")


@router.callback_query(F.data == "admin:users", IsAdmin())
async def admin_users(callback: CallbackQuery, db: Database) -> None:
    async with db.session() as session:
        users = await list_users(session, limit=20)
    lines = ["<b>Пользователи</b>"]
    for user in users:
        status = "активен" if access_is_active(user) else "нет доступа"
        username = f"@{user.username}" if user.username else "—"
        lines.append(
            f"<code>{user.id}</code> {html.escape(username)} · "
            f"{status} · {access_days_left(user)}д · "
            f"до {_date(user.access_expires_at)}"
        )
    if not users:
        lines.append("Пользователей пока нет.")
    lines.append("")
    lines.append("Продлить: <code>/extend ID ДНЕЙ [plan]</code>")
    lines.append("Отозвать: <code>/revoke_user ID</code>")
    await cast(Message, callback.message).answer("\n".join(lines), reply_markup=admin_menu())
    await callback.answer()


@router.callback_query(F.data == "admin:broadcast", IsAdmin())
async def admin_broadcast_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminFlow.broadcast)
    await cast(Message, callback.message).answer("Отправьте текст рассылки. /cancel — отмена.")
    await callback.answer()


@router.message(Command("cancel"), IsAdmin())
async def admin_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Действие отменено.", reply_markup=admin_menu())


@router.message(AdminFlow.broadcast, IsAdmin(), F.text, ~F.text.startswith("/"))
async def admin_broadcast_send(
    message: Message,
    state: FSMContext,
    db: Database,
    alerts,
) -> None:
    text = message.html_text
    async with db.session() as session:
        user_ids = await all_active_user_ids(session)
    await state.clear()
    status = await message.answer(f"Рассылка запущена для {len(user_ids)} пользователей...")
    sent = await alerts.broadcast(user_ids, text)
    await status.edit_text(f"Рассылка завершена: доставлено {sent} из {len(user_ids)}.")


@router.message(Command("genkey"), IsAdmin())
async def cmd_genkey(message: Message, db: Database) -> None:
    parts = (message.text or "").split()
    days = 30
    plan = "standard"
    note = ""
    if len(parts) > 1:
        try:
            days = max(1, int(parts[1]))
        except ValueError:
            await message.answer("Использование: /genkey 30 [plan] [note]")
            return
    if len(parts) > 2:
        plan = parts[2][:32]
    if len(parts) > 3:
        note = " ".join(parts[3:])
    async with db.session() as session:
        key, row = await create_access_key(
            session,
            plan=plan,
            duration_days=days,
            created_by=message.from_user.id if message.from_user else None,
            note=note,
        )
    await message.answer(
        f"Ключ #{row.id} на {days} дней, план {html.escape(plan)}:\n\n"
        f"<code>{html.escape(key)}</code>"
    )


@router.message(Command("keys"), IsAdmin())
async def cmd_keys(message: Message, db: Database) -> None:
    async with db.session() as session:
        keys = await list_keys(session, limit=30)
    lines = ["<b>Ключи</b>"]
    for row in keys:
        lines.append(
            f"#{row.id} ****-{row.key_hint} · {row.plan} · {row.duration_days}д · "
            f"{_key_status(row)} · by {row.activated_by or '—'}"
        )
    await message.answer("\n".join(lines))


@router.message(Command("users"), IsAdmin())
async def cmd_users(message: Message, db: Database) -> None:
    async with db.session() as session:
        users = await list_users(session, limit=30)
    lines = ["<b>Пользователи</b>"]
    for user in users:
        lines.append(
            f"<code>{user.id}</code> @{user.username or '—'} · "
            f"{'active' if access_is_active(user) else 'inactive'} · "
            f"{access_days_left(user)}д"
        )
    await message.answer("\n".join(lines))


@router.message(Command("stats"), IsAdmin())
async def cmd_stats(message: Message, db: Database) -> None:
    await message.answer(await _stats_text(db))


@router.message(Command("extend"), IsAdmin())
async def cmd_extend(message: Message, db: Database) -> None:
    parts = (message.text or "").split()
    if len(parts) < 3:
        await message.answer("Использование: /extend TELEGRAM_ID ДНЕЙ [plan]")
        return
    try:
        telegram_id = int(parts[1])
        days = int(parts[2])
    except ValueError:
        await message.answer("ID и дни должны быть числами.")
        return
    plan = parts[3] if len(parts) > 3 else None
    async with db.session() as session:
        try:
            user = await extend_user(session, telegram_id, days, plan)
        except ValueError as exc:
            await message.answer(str(exc))
            return
        expiry = user.access_expires_at
    await message.answer(f"Пользователь <code>{telegram_id}</code> продлён до {_date(expiry)}.")


@router.message(Command("revoke_user"), IsAdmin())
async def cmd_revoke_user(message: Message, db: Database) -> None:
    parts = (message.text or "").split()
    if len(parts) < 2:
        await message.answer("Использование: /revoke_user TELEGRAM_ID")
        return
    try:
        telegram_id = int(parts[1])
    except ValueError:
        await message.answer("ID должен быть числом.")
        return
    async with db.session() as session:
        removed = await revoke_user(session, telegram_id)
    await message.answer("Доступ отозван." if removed else "Пользователь не найден.")


@router.message(Command("revoke_key"), IsAdmin())
async def cmd_revoke_key(message: Message, db: Database) -> None:
    parts = (message.text or "").split()
    if len(parts) < 2:
        await message.answer("Использование: /revoke_key KEY_ID")
        return
    try:
        key_id = int(parts[1])
    except ValueError:
        await message.answer("ID ключа должен быть числом.")
        return
    async with db.session() as session:
        removed = await revoke_key(session, key_id)
    await message.answer("Ключ отозван." if removed else "Ключ не найден.")
