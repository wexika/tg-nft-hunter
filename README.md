# TG NFT Hunter

Telegram-бот, который ищет дешёвые лоты Telegram Gifts на Fragment и MRKT относительно флора и присылает уведомления подписчикам. Бот не покупает автоматически: он только находит и показывает лоты со ссылкой.

## Возможности

- Общий опрос Fragment и MRKT с низким request rate.
- Фильтры пользователя: площадка, коллекция, модель, фон, символ, максимальная цена, минимальная скидка, минимальный rarity score.
- Расчёт флора по коллекции и по точному набору трейтов, robust floor и медиана за 7 дней.
- Алерты с фото, ценой, скидкой, редкостью и кнопкой «Открыть лот».
- Защита от спама: cooldown на лот, лимит сообщений в минуту, повторный алерт при заметном падении цены.
- Доступ по ключам: администратор выдаёт ключ, пользователь активирует его в боте.
- Админ-панель: ключи, пользователи, статистика, продление, отзыв доступа, рассылка.
- История последних находок.
- SQLite для старта, PostgreSQL для production.

## Требования

- Python 3.11+ (проверено на 3.14).
- Токен Telegram-бота от [@BotFather](https://t.me/BotFather).
- Для MRKT: аккаунт Telegram, токен MRKT или Pyrogram StringSession. Используйте отдельный аккаунт, не основной.

## Быстрый старт

```bash
cd tg-nft-hunter
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env
```

Заполните `.env`:

```env
BOT_TOKEN=123456:AA...
ADMIN_IDS=ваш_telegram_id
```

Запуск:

```bash
python -m hunter.bot.main
# или
hunter-bot
```

При первом запуске таблицы SQLite создаются автоматически в `data/hunter.db`.

## Как пользоваться

1. Отправьте боту `/start`.
2. Нажмите «Фильтр» и выберите площадку, коллекцию, трейты, скидку и максимальную цену.
3. Сохраните фильтр. Он появится в «Мои фильтры», его можно выключить или удалить.
4. Бот пришлёт лот, когда цена будет ниже флора на заданный процент.
5. «Находки» показывают последние отправленные алерты.

`/help` — краткая справка. `/buy` — ссылка на FunPay, если задана. `/key HUNT-...` — активация ключа.

## Доступ и FunPay

Администратор создаёт ключ командой:

```text
/genkey 30 standard клиент_из_funpay
```

Или через `/admin` → «Ключи» → кнопка на 7/30/90/365 дней. Ключ показывается один раз, его нужно скопировать и передать покупателю.

Пользователь активирует ключ:

```text
/key HUNT-ABCD-EFGH-IJKL
```

Ключ одноразовый. Продление добавляет дни к текущей дате окончания. Отзыв доступа:

```text
/revoke_user 123456789
```

## Команды администратора

| Команда | Назначение |
| --- | --- |
| `/admin` | Админ-панель и статистика |
| `/genkey 30 [plan] [note]` | Создать ключ на 30 дней |
| `/keys` | Последние ключи |
| `/revoke_key 12` | Отозвать неактивированный ключ |
| `/users` | Пользователи и сроки доступа |
| `/extend 123456789 30 [plan]` | Продлить доступ |
| `/revoke_user 123456789` | Отозвать доступ |
| `/stats` | Статистика |
| `/broadcast` | Рассылка активным подписчикам |

## MRKT: авторизация

MRKT не отдаёт листинги без токена. Есть три варианта:

1. `MRKT_AUTH_TOKEN` — готовый токен. Быстро, но токен живёт ограниченное время.
2. `MRKT_INIT_DATA` — initData из WebApp, бот один раз обменяет его на токен.
3. `TELEGRAM_SESSION` — Pyrogram StringSession; бот сам получает initData через `RequestAppWebView` и обновляет токен.

Установка Pyrogram:

```bash
pip install -e '.[mrkt-auth]'
```

Создание сессии:

```bash
TELEGRAM_API_ID=123 TELEGRAM_API_HASH=... python scripts/create_telegram_session.py
```

Полученный `TELEGRAM_SESSION` добавьте в `.env`. Проверка токена:

```bash
python scripts/mrkt_login.py
```

Без токена MRKT-поллер отключается с предупреждением в логе; Fragment продолжает работать.

## Проверка Fragment

```bash
python scripts/smoke_fragment.py
```

Скрипт делает живой поиск по `plushpepe`, парсит цены и обогащает первые лоты трейтами. Это лучший способ проверить, что Fragment не изменил разметку.

## Тесты и линтеры

```bash
pytest
ruff check src scripts tests
mypy src
```

Тесты не ходят в сеть: Fragment-разметка и MRKT-маппинг проверяются на фикстурах. Живой Fragment-тест вынесен в `scripts/smoke_fragment.py`.

## База данных и миграции

Для SQLite бот при первом запуске создаёт таблицы автоматически. Для production лучше применять Alembic:

```bash
alembic upgrade head
```

Если база уже создана ботом и вы хотите перейти на миграции, один раз зафиксируйте текущую схему:

```bash
alembic stamp head
```

Новая миграция после изменения моделей:

```bash
alembic revision --autogenerate -m "add column"
alembic upgrade head
```

## Docker

```bash
cp .env.example .env
# заполните .env
docker compose up -d --build
docker compose logs -f bot
```

SQLite-файл хранится в volume `./data`. Для PostgreSQL раскомментируйте сервис `db` и используйте:

```env
DATABASE_URL=postgresql+asyncpg://hunter:hunter@db:5432/hunter
```

Не забудьте установить extra `postgres`: `pip install -e '.[postgres]'` (в Docker это уже учтено).

## GitHub Actions + Supabase

Бесплатный вариант без своего сервера: публичный GitHub-репозиторий, Supabase Postgres и scheduled workflow, который держит бота окнами по 5 ч 45 мин каждые 6 часов.

Ограничения:

- это не гарантированный 24/7: GitHub может задержать или пропустить запуск;
- между окнами есть пауза до 15 минут;
- FSM в памяти сбрасывается при перезапуске;
- GitHub Actions не предназначен для постоянного хостинга, поэтому схема подходит только для небольшого числа пользователей;
- для Supabase pooler соединение шифруется, но сертификат не проверяется: это компромисс ради совместимости с бесплатным Supabase.

Настройка:

1. Создайте публичный репозиторий и запушьте код.
2. Создайте бесплатный проект Supabase.
3. В **Project Settings → Database → Connection string → Session pooler** скопируйте URI.
4. В GitHub откройте **Settings → Secrets and variables → Actions** и добавьте:
   - `BOT_TOKEN` — токен от @BotFather;
   - `ADMIN_IDS` — Telegram ID администраторов через запятую;
   - `DATABASE_URL` — URI Supabase. Можно вставить `postgresql://...`, бот сам заменит на `postgresql+asyncpg://`.
5. При необходимости добавьте MRKT-секреты: `MRKT_AUTH_TOKEN`, `MRKT_INIT_DATA`, `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_SESSION`, `PROXY_URL`.
6. Откройте **Actions → Hunter → Run workflow**. Для первой проверки укажите `duration_seconds` = `120`, затем запускайте полное окно `20700`.

Workflow сам применяет `alembic upgrade head` и включает SSL для Supabase. Значения секретов не попадают в репозиторий и логи.

## Архитектура

```text
src/hunter/
  config.py             настройки из .env
  domain.py             Listing, DealCriteria, FloorInfo, редкость
  db/                   SQLAlchemy-таблицы, engine, репозиторий
  markets/fragment.py   поиск через ajax API Fragment + HTML-парсер
  markets/mrkt.py       /gifts/saling, маппинг цен и редкости
  markets/mrkt_auth.py  обмен initData на токен, Pyrogram-обновление
  engine/floors.py      флор, robust floor, медиана 7 дней
  engine/deals.py       проверка фильтров и расчёт скидки
  services/scheduler.py общий поллер, дедупликация запросов, алерты
  services/alerts.py    форматирование и отправка сообщений
  services/subscriptions.py ключи и подписки
  bot/                  aiogram-роутеры, FSM, клавиатуры
scripts/                живая проверка и авторизация MRKT
tests/                  парсеры, сделки, БД, ключи
```

Один поллер на площадку обслуживает всех пользователей. Фильтры объединяются в запросы, результаты дедуплицируются, флор пересчитывается после каждого прохода. Пользовательские фильтры проверяются по сохранённым лотам.

## Ограничения и безопасность

- Fragment и MRKT — неофициальные источники. Разметка и API могут меняться; парсеры нужно периодически проверять.
- Не уменьшайте интервалы опроса без необходимости: высокий request rate приводит к 429 и блокировкам.
- Не используйте основной Telegram-аккаунт для MRKT-авторизации.
- Бот не выполняет автопокупку и не хранит seed-фразы.
- `.env`, `*.session` и база данных не должны попадать в git.
- Перед продажей доступа проверьте правила FunPay и Telegram, а также налоговые требования вашей юрисдикции.

## Roadmap

- Автоматически применять Alembic при старте в production.
- Web-панель администратора.
- Учёт комиссий и net-цены.
- Поддержка нескольких получателей алертов на один фильтр.
- Метрики Prometheus и healthcheck.
