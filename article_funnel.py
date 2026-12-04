"""Связь входа через статью с принятой заявкой сайта и статусом её заказа."""
import logging
import re
from pathlib import Path

import db

log = logging.getLogger(__name__)
SWITCH = Path("/data/article-funnel.off")
SESSION_ID = re.compile(r"[a-z0-9]{16}")
CHANNELS = {
    "yandex": "Яндекс",
    "google": "Google",
    "ads": "Реклама с меткой",
    "maps": "Яндекс Карты",
    "external": "Другие источники",
    "direct": "Без источника",
}


def enabled() -> bool:
    try:
        return not SWITCH.exists()
    except OSError:
        return False


async def link_request(request_id: int, session_id: object) -> None:
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id) or not enabled():
        return
    try:
        await db.execute("INSERT OR IGNORE INTO article_request_sessions(request_id, sid) VALUES (?, ?)",
                         (request_id, session_id))
    except Exception:
        # Заявка уже принята. Ошибка аналитики не должна менять ответ клиенту.
        log.exception("Не удалось связать заявку %s с визитом", request_id)


async def collect(since: str, channel: str) -> list[dict]:
    return await db.fetch_all(
        """
        WITH entries AS (
            SELECT e.sid, e.vid, e.path, e.ts, e.target='article_funnel' AS measured,
                CASE
                    WHEN e.ref = 'ads' THEN 'ads'
                    WHEN e.ref = 'maps:yandex' THEN 'maps'
                    WHEN LOWER(e.ref) IN ('yandex.ru', 'ya.ru', 'yandex.com', 'yandex.by', 'yandex.kz')
                        THEN 'yandex'
                    WHEN LOWER(e.ref) IN ('google.ru', 'google.com', 'google.by', 'google.kz')
                        THEN 'google'
                    WHEN COALESCE(e.ref, '') = '' THEN 'direct'
                    ELSE 'external'
                END AS channel
            FROM analytics_events e
            WHERE e.source='web' AND e.type='pv' AND e.path GLOB '/stati/?*' AND e.ts>=?
              AND e.id = (SELECT MIN(x.id) FROM analytics_events x
                          WHERE x.sid=e.sid AND x.source='web' AND x.type='pv')
        )
        SELECT e.path, e.channel, COUNT(DISTINCT e.vid) AS visitors, COUNT(DISTINCT e.sid) AS visits,
            COUNT(DISTINCT CASE WHEN EXISTS (
                SELECT 1 FROM analytics_events f
                WHERE f.sid=e.sid AND f.source='web' AND f.type='pv' AND f.path='/request' AND f.ts>=e.ts
            ) THEN e.sid END) AS opened,
            COUNT(DISTINCT CASE WHEN e.measured THEN e.sid END) AS measured,
            COUNT(DISTINCT CASE WHEN r.id IS NOT NULL THEN e.sid END) AS converted,
            COUNT(DISTINCT r.id) AS requests,
            COUNT(DISTINCT o.id) AS orders,
            COUNT(DISTINCT CASE WHEN o.status='completed' THEN o.id END) AS completed,
            COUNT(DISTINCT CASE WHEN o.status='cancelled' THEN o.id END) AS cancelled
        FROM entries e
        LEFT JOIN article_request_sessions a ON a.sid=e.sid AND e.measured
        LEFT JOIN web_requests r ON r.id=a.request_id AND r.created_at>=e.ts
        LEFT JOIN orders o ON o.id=r.order_id
        WHERE (?='' OR e.channel=?)
        GROUP BY e.path, e.channel
        ORDER BY completed DESC, requests DESC, visits DESC, e.path, e.channel
        """, (since, channel, channel),
    )
