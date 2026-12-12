"""Слой доступа к SQLite (aiosqlite) + простые миграции.

Принцип: schema.sql = версия 1. Любое следующее изменение схемы — новая запись
в MIGRATIONS (номер версии → SQL). При старте бот применяет всё, чего ещё нет.
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

from config import config

log = logging.getLogger(__name__)

SCHEMA_FILE = Path(__file__).parent / "schema.sql"

# Будущие миграции добавляем сюда. Пример:
# MIGRATIONS = {2: "ALTER TABLE orders ADD COLUMN comment TEXT;"}
MIGRATIONS: dict[int, str] = {
    37: "ALTER TABLE web_requests ADD COLUMN map_source TEXT;",
    38: "ALTER TABLE orders ADD COLUMN map_source TEXT;",
    # Заявка с сайта → визит собственного счётчика.
    36: """
    CREATE TABLE IF NOT EXISTS article_request_sessions (
        request_id INTEGER PRIMARY KEY REFERENCES web_requests(id) ON DELETE CASCADE,
        sid TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_article_request_sid ON article_request_sessions(sid);
    """,
    # 2: проверка адреса по карте. outside_mkad у клиента — «адрес из профиля за МКАД»;
    #    address_unverified у заказа — карта была недоступна или клиент оставил адрес как написал.
    2: """
    ALTER TABLE users ADD COLUMN outside_mkad INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE users ADD COLUMN address_verified INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE orders ADD COLUMN address_unverified INTEGER NOT NULL DEFAULT 0;
    """,
    # 3: праздничные дни из коробки (иначе надбавка за праздники не работала, пока админ не внесёт даты).
    #    Список правится командами /holiday_add и /holiday_del.
    # 5: стадия лида: 1 — оставил телефон, 2 — оставил адрес (чтобы админу не слать одно и то же дважды)
    5: "ALTER TABLE users ADD COLUMN lead_stage INTEGER NOT NULL DEFAULT 0;",
    # 6: когда клиент удалил данные (старые заказы ему больше не показываем), способ связи, комментарий к заказу
    6: """
    ALTER TABLE users ADD COLUMN erased_at TEXT;
    ALTER TABLE users ADD COLUMN contact_pref TEXT NOT NULL DEFAULT 'telegram';
    ALTER TABLE orders ADD COLUMN comment TEXT;
    """,
    # 7: служебные значения (какое обновление уже объявлено админам)
    7: "CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);",
    # 8: заявки с сайта (клиенты без Telegram); с клиентом связывается админ по телефону
    8: """
    CREATE TABLE IF NOT EXISTS web_requests (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        service_id   INTEGER REFERENCES services(id),
        name         TEXT NOT NULL,
        phone        TEXT NOT NULL,
        contact_pref TEXT NOT NULL DEFAULT 'call',
        address      TEXT NOT NULL,
        when_text    TEXT,
        pet          TEXT,
        comment      TEXT,
        status       TEXT NOT NULL DEFAULT 'new',
        created_at   TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at   TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
    # 9: веб-версия бота (/chat): лента событий для браузера, сессии, одноразовые ссылки входа админа, файлы
    9: """
    CREATE TABLE IF NOT EXISTS web_sessions (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        token_hash TEXT NOT NULL UNIQUE,
        uid        INTEGER NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS web_events (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        uid        INTEGER NOT NULL,
        op         TEXT NOT NULL,
        mid        INTEGER,
        payload    TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE INDEX IF NOT EXISTS idx_web_events_uid ON web_events(uid, id);
    CREATE TABLE IF NOT EXISTS web_login (
        token_hash TEXT PRIMARY KEY,
        tg_id      INTEGER NOT NULL,
        used       INTEGER NOT NULL DEFAULT 0,
        expires_at TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS web_files (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        uid        INTEGER NOT NULL,
        name       TEXT NOT NULL,
        data       BLOB NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
    # 10: зоотакси можно заказать для другого человека: его имя и телефон для связи
    10: """
    ALTER TABLE orders ADD COLUMN rider_name TEXT;
    ALTER TABLE orders ADD COLUMN rider_phone TEXT;
    """,
    # 11: портал администратора: переписка с клиентами и исполнителями, общий чат по заказу,
    #     коды входа (Telegram/почта), привязка веб-клиента к Telegram для проверки
    11: """
    CREATE TABLE IF NOT EXISTS messages (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        party_tg_id INTEGER NOT NULL,
        party_kind  TEXT NOT NULL,
        direction   TEXT NOT NULL,
        text        TEXT NOT NULL,
        order_id    INTEGER,
        author      TEXT,
        created_at  TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE INDEX IF NOT EXISTS idx_messages_party ON messages(party_tg_id, id);
    CREATE TABLE IF NOT EXISTS rooms (
        order_id       INTEGER PRIMARY KEY,
        client_tg_id   INTEGER NOT NULL,
        executor_tg_id INTEGER NOT NULL,
        open           INTEGER NOT NULL DEFAULT 1,
        created_at     TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at     TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS login_codes (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        tg_id      INTEGER NOT NULL,
        code_hash  TEXT NOT NULL,
        via        TEXT NOT NULL,
        attempts   INTEGER NOT NULL DEFAULT 0,
        used       INTEGER NOT NULL DEFAULT 0,
        expires_at TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS web_links (
        token_hash TEXT PRIMARY KEY,
        web_uid    INTEGER NOT NULL,
        tg_id      INTEGER,
        used       INTEGER NOT NULL DEFAULT 0,
        expires_at TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    ALTER TABLE users ADD COLUMN verified_tg_id INTEGER;
    ALTER TABLE web_requests ADD COLUMN admin_note TEXT;
    """,
    # 12: чем подтверждён телефон клиента: 'telegram' (номер со своей кнопки), 'yandex' (Яндекс ID), пусто — не подтверждён
    12: "ALTER TABLE users ADD COLUMN phone_verified TEXT;",
    # 13: журнал заказа хранит формулу цены на момент создания (см. orders.price_note)
    13: "ALTER TABLE order_statuses_log ADD COLUMN note TEXT;",
    # 15: подписки браузеров на уведомления (Web Push, см. webpush.py)
    15: """
    CREATE TABLE IF NOT EXISTS push_subs (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        uid        INTEGER NOT NULL,
        endpoint   TEXT NOT NULL UNIQUE,
        p256dh     TEXT NOT NULL,
        auth       TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE INDEX IF NOT EXISTS idx_push_subs_uid ON push_subs(uid);
    """,
    # 16: доверенные устройства: вход запоминает название устройства (см. webchat.device_label), в портале его можно отозвать
    16: "ALTER TABLE web_sessions ADD COLUMN device TEXT;",
    # 17: зоотакси по формуле Яндекс Такси («Эконом», Москва): цена услуги — посадка 189 ₽, дальше км и минуты
    #     по маршруту (taxi.py). Меняем только старую стартовую цену 1200 — цену, заданную админом, не трогаем.
    17: "UPDATE services SET base_price=189 WHERE code='taxi' AND base_price=1200;",
    # 18: ключи доступа (Face ID / Touch ID) администратора, см. passkeys.py: открытый ключ, счётчик, название устройства
    18: """
    CREATE TABLE IF NOT EXISTS passkeys (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        uid        INTEGER NOT NULL,
        cred_id    TEXT NOT NULL UNIQUE,
        public_key TEXT NOT NULL,
        sign_count INTEGER NOT NULL DEFAULT 0,
        device     TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        last_used  TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_passkeys_uid ON passkeys(uid);
    """,
    # 19: общая наценка сервиса (в процентах, по умолчанию 0 — цены не меняются); правится на странице «Тарифы» портала
    19: """
INSERT INTO price_rules (service_id, name, condition_type, effect_type, value, sort_order)
SELECT NULL, 'Наценка сервиса', 'always', 'percent', 0, 5
WHERE NOT EXISTS (SELECT 1 FROM price_rules WHERE condition_type='always');
""",
    # 20: заявка с сайта помнит гостя (чат с админом), устройство и IP; сессия — последний IP и время визита
    20: """
    ALTER TABLE web_requests ADD COLUMN web_uid INTEGER;
    ALTER TABLE web_requests ADD COLUMN ip TEXT;
    ALTER TABLE web_requests ADD COLUMN device TEXT;
    ALTER TABLE web_sessions ADD COLUMN ip TEXT;
    ALTER TABLE web_sessions ADD COLUMN seen_at TEXT;
    """,
    # 21: методика цен (ноябрь 2026): база — рыночная цена исполнителя (Dogsy, Яндекс Услуги, «Наша няня»), клиент платит
    #     базу + наценку сервиса 30 %. Меняем только прежние стартовые значения — цены, заданные админом, не трогаем.
    21: """
UPDATE services SET base_price=700  WHERE code='walk30'         AND base_price=400;
UPDATE services SET base_price=1000 WHERE code='walk60'         AND base_price=700;
UPDATE services SET base_price=800  WHERE code='sitter_visit'   AND base_price=600;
UPDATE services SET base_price=3000 WHERE code='sitter_live'    AND base_price=2500;
UPDATE services SET base_price=1600 WHERE code='boarding_hotel' AND base_price=1800;
UPDATE price_rules SET effect_type='percent', value=20  WHERE condition_type='pet_size_l'   AND effect_type='fixed' AND value=100 AND service_id IS NULL;
UPDATE price_rules SET value=300 WHERE condition_type='urgent_today' AND effect_type='fixed' AND value=200 AND service_id IS NULL;
UPDATE price_rules SET value=30  WHERE condition_type='always' AND effect_type='percent' AND value=0 AND service_id IS NULL;
""",
    # 22: собственная аналитика посещений сайта и бота (см. analytics.py): события, без имён и текстов сообщений
    22: """
CREATE TABLE IF NOT EXISTS analytics_events (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT NOT NULL DEFAULT (datetime('now')),
    source  TEXT NOT NULL,          -- 'web' | 'bot'
    vid     TEXT NOT NULL,          -- посетитель: случайный код из браузера или tg:<id>
    sid     TEXT NOT NULL,          -- сессия (до 30 минут тишины)
    type    TEXT NOT NULL,          -- web: pv click scroll ping leave focus submit; bot: cmd btn msg
    path    TEXT, target TEXT, value INTEGER, state TEXT,
    device  TEXT, browser TEXT, os TEXT, ref TEXT,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_an_src_ts ON analytics_events(source, ts);
CREATE INDEX IF NOT EXISTS idx_an_sid ON analytics_events(sid);
CREATE INDEX IF NOT EXISTS idx_an_vid ON analytics_events(vid, ts);
""",
    # 24: свои учётки владельца, которые аналитика не считает (см. analytics.ignore_user)
    24: """
CREATE TABLE IF NOT EXISTS analytics_ignore (
    tg_id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
""",
    # 25: устройства владельца в браузере: код посетителя (zc_a) помечается как «свой», его заходы не считаются
    25: """
CREATE TABLE IF NOT EXISTS analytics_ignore_vid (
    vid TEXT PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
""",
    # 26: ожидающие входы на сайт и одноразовые коды — в базе, чтобы переживать перезапуск (loginstore.py)
    26: """
CREATE TABLE IF NOT EXISTS pending_logins (
    k    TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    exp  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pending_logins_exp ON pending_logins(exp);
""",
    # 31: цена «Экспресса»: по умолчанию +50% (размер выбран разработчиком, владелец меняет на странице «Тарифы»)
    # 33: ссылки исполнителя (соцсети, Telegram), которые админ вносит в веб-форме
    # Новые исходные ставки для прежних стандартных и проверенных публичных цен.
    35: """
    ALTER TABLE services ADD COLUMN dog_base_price INTEGER;
    UPDATE services SET base_price=500 WHERE code='walk30' AND base_price IN (450,700);
    UPDATE services SET base_price=615 WHERE code='walk60' AND base_price IN (700,1000);
    UPDATE services SET base_price=692 WHERE code='sitter_visit' AND base_price=800;
    UPDATE services SET base_price=2769 WHERE code='sitter_live' AND base_price=3000;
    UPDATE services SET base_price=654, dog_base_price=923 WHERE code='boarding_home' AND base_price IN (910,1500);
    UPDATE services SET base_price=1231 WHERE code='boarding_hotel' AND base_price IN (910,1600);
    """,
    34: """
    ALTER TABLE web_requests ADD COLUMN match_tier TEXT;
    ALTER TABLE orders ADD COLUMN match_tier TEXT;
    ALTER TABLE orders ADD COLUMN match_fee INTEGER;
    """,
    # 33: ссылки исполнителя (соцсети, Telegram), которые админ вносит в веб-форму
    33: "ALTER TABLE executors ADD COLUMN links TEXT;",
    # 32: «Экспресс» в заказе бота и веб-чата: срочная подача, бургунди у админа
    32: "ALTER TABLE orders ADD COLUMN express INTEGER NOT NULL DEFAULT 0;",
    31: """
INSERT INTO price_rules (service_id, name, condition_type, effect_type, value, sort_order)
SELECT NULL, 'Экспресс (срочная подача)', 'express', 'percent', 50, 6
WHERE NOT EXISTS (SELECT 1 FROM price_rules WHERE condition_type='express' AND service_id IS NULL);
""",
    # 30: «Экспресс» — галочка в заявке с сайта: заказ за считанные минуты, дороже, акцентный цвет у админа
    30: "ALTER TABLE web_requests ADD COLUMN express INTEGER NOT NULL DEFAULT 0;",
    # 29: вход клиента по почте и паролю (pwlogin.py): непроверенная почта и хеш пароля, отдельно от users.email
    29: """ALTER TABLE users ADD COLUMN login_email TEXT;
ALTER TABLE users ADD COLUMN pw_hash TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_login_email ON users(login_email);""",
    # 28: заявка с сайта → заказ бота (web_orders.make_order); только добавление столбца
    28: "ALTER TABLE web_requests ADD COLUMN order_id INTEGER;",
    # 27: откуда клиент узнал о сервисе (один вопрос после первой заявки)
    27: "ALTER TABLE users ADD COLUMN heard_from TEXT;",
    # 23: почта клиента — вход и регистрация по коду из письма (webchat.post_login_email)
    23: """
ALTER TABLE users ADD COLUMN email TEXT;
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
""",
    # 26: bounded retries for reminder delivery; terminal_reason distinguishes failed/skipped from sent.
    26: """
ALTER TABLE reminders ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE reminders ADD COLUMN terminal_reason TEXT;
CREATE INDEX IF NOT EXISTS idx_reminders_due_retry ON reminders(sent, terminal_reason, send_at);
""",
    # 14: шаги диалога (FSM) — в базе, чтобы переживать перезапуск бота (см. fsm_store.py)
    14: """
    CREATE TABLE IF NOT EXISTS fsm (
        key TEXT PRIMARY KEY,
        state TEXT,
        data TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
    # 4: повадки питомца (анкета для выгульщика): коды через запятую, см. traits.py
    4: "ALTER TABLE pets ADD COLUMN traits TEXT;",
    3: """
    INSERT OR IGNORE INTO holidays (day, title) VALUES
        ('2026-11-04','День народного единства'),
        ('2026-12-31','Новогодняя ночь'),
        ('2027-01-01','Новогодние каникулы'),
        ('2027-01-02','Новогодние каникулы'),
        ('2027-01-03','Новогодние каникулы'),
        ('2027-01-04','Новогодние каникулы'),
        ('2027-01-05','Новогодние каникулы'),
        ('2027-01-06','Новогодние каникулы'),
        ('2027-01-07','Рождество'),
        ('2027-01-08','Новогодние каникулы'),
        ('2027-02-23','День защитника Отечества'),
        ('2027-03-08','Международный женский день'),
        ('2027-05-01','Праздник весны и труда'),
        ('2027-05-09','День Победы'),
        ('2027-06-12','День России'),
        ('2027-11-04','День народного единства'),
        ('2027-12-31','Новогодняя ночь');
    """,
}


async def get_conn(daemon: bool = False) -> aiosqlite.Connection:
    """Открыть соединение. Row-фабрика позволяет обращаться к колонкам по имени.
    daemon=True — для долгоживущего общего соединения: его поток не держит процесс при перезапуске."""
    pending = aiosqlite.connect(config.db_path)
    if daemon and hasattr(pending, "_thread"):        # в тестах connect бывает подменён
        pending._thread.daemon = True
    conn = await pending
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON")
    await conn.execute("PRAGMA busy_timeout = 5000")   # соседнее соединение пишет — подождать, а не падать
    return conn


# Общее соединение для одиночных запросов (fetch_one/fetch_all/execute). Раньше каждый запрос открывал новое:
# поток + открытие файла на сетевом диске хостинга — главная отвечала ~850 мс вместо ~200. Транзакции
# (transaction()) по-прежнему идут на своём соединении. Файл базы заменили (тесты, восстановление из копии) —
# соединение откроется заново.
_shared: aiosqlite.Connection | None = None
_shared_id: tuple | None = None
_shared_loop = None
_write_lock: asyncio.Lock | None = None
_write_lock_loop = None


def _wlock() -> asyncio.Lock:
    """Записи на общем соединении — по одной: откат неудачной записи не должен задеть чужую незафиксированную."""
    global _write_lock, _write_lock_loop
    loop = asyncio.get_running_loop()
    if _write_lock is None or _write_lock_loop is not loop:
        _write_lock, _write_lock_loop = asyncio.Lock(), loop
    return _write_lock


def _file_id() -> tuple | None:
    try:
        st = os.stat(config.db_path)
        return (st.st_dev, st.st_ino)
    except OSError:
        return None


async def _conn() -> aiosqlite.Connection:
    """Общее соединение. Открывается заново, если заменили файл базы, сменился цикл событий
    (тесты) или поток соединения остановился — запросы не должны повиснуть навсегда."""
    global _shared, _shared_id, _shared_loop
    loop = asyncio.get_running_loop()
    alive = _shared is not None and _shared._thread.is_alive()
    if not alive or _file_id() != _shared_id or _shared_loop is not loop:
        if alive and _shared_loop is loop:
            await close_shared()
        else:
            _drop_shared()
        _shared = await get_conn(daemon=True)
        _shared_id, _shared_loop = _file_id(), loop
    return _shared


def _drop_shared() -> None:
    """Бросить соединение из другого цикла событий: просим поток остановиться, не дожидаясь ответа."""
    global _shared, _shared_id, _shared_loop
    if _shared is not None:
        try:
            _shared.stop()                                 # закрыть sqlite и завершить поток (ответ не ждём)
        except Exception:
            pass
    _shared, _shared_id, _shared_loop = None, None, None


async def close_shared() -> None:
    global _shared, _shared_id, _shared_loop
    if _shared is not None:
        old, _shared, _shared_id, _shared_loop = _shared, None, None, None
        try:
            await old.close()
        except Exception:
            pass


async def current_version(conn: aiosqlite.Connection) -> int:
    """Текущая версия схемы (0 — БД пустая)."""
    cur = await conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_version'"
    )
    if not await cur.fetchone():
        return 0
    cur = await conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_version")
    row = await cur.fetchone()
    return row["v"]


async def init_db() -> None:
    """Создать БД и применить недостающие миграции. Вызывается при старте бота."""
    conn = await get_conn()
    try:
        await conn.execute("PRAGMA journal_mode = WAL")
        version = await current_version(conn)

        if version == 0:
            log.info("Создаю БД из schema.sql (версия 1)")
            await conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
            await conn.execute("INSERT INTO schema_version (version) VALUES (1)")
            await conn.commit()
            version = 1

        for v in sorted(MIGRATIONS):
            if v > version:
                log.info("Применяю миграцию %s", v)
                await conn.executescript(MIGRATIONS[v])
                await conn.execute("INSERT INTO schema_version (version) VALUES (?)", (v,))
                await conn.commit()
    finally:
        await conn.close()


# ---------- Небольшие хелперы, чтобы не плодить boilerplate в хендлерах ----------

async def fetch_one(sql: str, params: tuple = ()) -> dict | None:
    conn = await _conn()
    async with conn.execute(sql, params) as cur:          # курсор закрыт сразу — чтение не держит блокировку
        row = await cur.fetchone()
    return dict(row) if row else None


async def fetch_all(sql: str, params: tuple = ()) -> list[dict]:
    conn = await _conn()
    async with conn.execute(sql, params) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def execute(sql: str, params: tuple = ()) -> int:
    """Выполнить запись. Возвращает lastrowid.
    updated_at обновляем явно в SQL там, где это UPDATE (см. touch())."""
    async with _wlock():
        conn = await _conn()
        try:
            async with conn.execute(sql, params) as cur:
                rowid = cur.lastrowid
            await conn.commit()
            return rowid
        except BaseException:
            await conn.rollback()                         # не оставлять открытую транзакцию с блокировкой
            raise


@asynccontextmanager
async def transaction(*, immediate=False):
    """Несколько запросов как одно целое: либо все применились, либо ни один.
    Использование:  async with db.transaction() as conn:  await conn.execute(...)"""
    conn = await get_conn()
    try:
        await conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
        yield conn
        await conn.commit()
    except BaseException:
        await conn.rollback()
        raise
    finally:
        await conn.close()


def touch() -> str:
    """Фрагмент SQL для обновления updated_at: UPDATE t SET x=?, {touch()} WHERE ..."""
    return "updated_at = datetime('now')"
