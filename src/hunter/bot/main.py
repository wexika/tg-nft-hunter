from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from hunter.bot.handlers import admin, filters, history, start, watchlist
from hunter.bot.middlewares.access import AccessMiddleware
from hunter.config import get_settings
from hunter.db.engine import Database
from hunter.db.repo import sync_admin_flags
from hunter.markets.fragment import FragmentClient
from hunter.markets.mrkt import MrktClient
from hunter.markets.mrkt_auth import MrktAuth
from hunter.services.alerts import AlertService
from hunter.services.scheduler import HunterScheduler

logger = logging.getLogger(__name__)


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_routers(
        start.router,
        admin.router,
        filters.router,
        watchlist.router,
        history.router,
    )
    return dp


async def run() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not settings.bot_token:
        print("BOT_TOKEN не задан. Скопируйте .env.example в .env и заполните токен.")
        raise SystemExit(1)

    settings.ensure_data_dir()
    db = Database(settings.database_url, ssl=settings.database_ssl)
    await db.init()
    async with db.session() as session:
        demoted, promoted = await sync_admin_flags(session, settings.admin_id_set)
    logger.info("Admin flags synced: demoted=%s promoted=%s", demoted, promoted)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = build_dispatcher()
    access = AccessMiddleware(db, settings)
    dp.message.outer_middleware(access)
    dp.callback_query.outer_middleware(access)

    alerts = AlertService(bot, settings)
    fragment = FragmentClient(settings.fragment_base_url)
    mrkt_auth = MrktAuth(
        api_base=settings.mrkt_api_base,
        api_id=settings.telegram_api_id,
        api_hash=settings.telegram_api_hash,
        session_string=settings.telegram_session,
        init_data=settings.mrkt_init_data,
        proxy_url=settings.proxy_url,
    )
    mrkt = MrktClient(
        api_base=settings.mrkt_api_base,
        token=settings.mrkt_auth_token,
        auth=mrkt_auth,
        proxy_url=settings.proxy_url,
    )
    scheduler = HunterScheduler(settings, db, alerts, fragment, mrkt)

    dp.workflow_data.update(
        {
            "settings": settings,
            "db": db,
            "alerts": alerts,
            "fragment": fragment,
            "mrkt": mrkt,
            "scheduler": scheduler,
        }
    )

    await scheduler.start()
    logger.info("Bot started")
    try:
        await dp.start_polling(
            bot,
            allowed_updates=["message", "callback_query"],
        )
    finally:
        await scheduler.stop()
        await fragment.close()
        await mrkt.close()
        await db.close()
        await bot.session.close()
        logger.info("Bot stopped")


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except SystemExit:
        raise
    except Exception:
        logger.exception("Fatal error")
        sys.exit(1)


if __name__ == "__main__":
    main()
