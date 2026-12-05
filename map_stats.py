"""Источник 2ГИС и результаты за оплаченный период."""
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

import db
from config import config

COOKIE = "zc_map_source"
SOURCES = ("2gis", "2gis_paid")
SWITCH = Path("/data/2gis-report.off")


def enabled():
    try:
        return not SWITCH.exists()
    except OSError:
        return False


def incoming(request):
    if request.headers.get("DNT") == "1":
        return ""
    if request.query.get("utm_source", "").lower() == "2gis":
        return "2gis_paid" if request.query.get("utm_medium", "").lower() in {"paid_maps", "cpc", "paid"} else "2gis"
    try:
        host = urlsplit(request.headers.get("Referer", "")).hostname or ""
    except ValueError:
        return ""
    if any(host == domain or host.endswith("." + domain) for domain in ("2gis.ru", "2gis.com", "2gis.kz")):
        return "2gis"
    return ""


@web.middleware
async def remember(request, handler):
    response = await handler(request)
    if request.method == "GET" and response.status == 200 and (
        request.path == "/" or response.content_type == "text/html"
    ) and not request.path.startswith("/portal"):
        source = incoming(request)
        if source and enabled():
            response.headers["Cache-Control"] = "private, no-store"
            response.set_cookie(COOKIE, source, max_age=1800, httponly=True, samesite="Lax",
                                secure=request.scheme == "https" or request.headers.get("X-Forwarded-Proto") == "https")
    return response


def request_source(request):
    if request.headers.get("DNT") == "1" or not enabled():
        return None
    source = request.cookies.get(COOKIE)
    return incoming(request) or (source if source in SOURCES else None)


def period_bounds(start, end):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if last < first:
        raise ValueError
    return tuple(datetime.combine(d, time.min, tzinfo=config.tz).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                 for d in (first, last + timedelta(days=1)))


async def totals(start, end):
    first, last = period_bounds(start, end)
    return await db.fetch_one(
        """
        WITH leads AS (
            SELECT id, order_id, map_source FROM web_requests
            WHERE map_source IN ('2gis','2gis_paid') AND created_at>=? AND created_at<?
        ), attributed AS (
            SELECT order_id AS id, map_source AS source FROM leads WHERE order_id IS NOT NULL
            UNION ALL
            SELECT o.id, o.map_source FROM orders o
            WHERE o.map_source IN ('2gis','2gis_paid') AND o.created_at>=? AND o.created_at<?
              AND NOT EXISTS (SELECT 1 FROM web_requests r
                              WHERE r.order_id=o.id AND r.map_source IN ('2gis','2gis_paid'))
        ), grouped AS (
            SELECT id, MAX(source='2gis_paid') AS paid FROM attributed GROUP BY id
        )
        SELECT (SELECT COUNT(*) FROM leads) AS requests,
               (SELECT COUNT(*) FROM leads WHERE map_source='2gis_paid') AS paid_requests,
               COUNT(*) AS orders,
               COUNT(CASE WHEN o.status='completed' THEN 1 END) AS completed,
               COUNT(CASE WHEN o.status='completed' AND g.paid THEN 1 END) AS paid_completed,
               COUNT(CASE WHEN o.status='cancelled' THEN 1 END) AS cancelled
        FROM grouped g JOIN orders o ON o.id=g.id
        """, (first, last, first, last))


def source_form(source):
    action = "clear_2gis" if source in SOURCES else "mark_2gis"
    label = "Убрать отметку 2ГИС" if source in SOURCES else "Отметить источник 2ГИС"
    badge = {"2gis": "Источник: 2ГИС", "2gis_paid": "Источник: реклама 2ГИС"}.get(source, "")
    detail = f"<p>{badge}</p>" if badge else ""
    return (f'<form method="post" class="card" style="padding:14px">{detail}'
            f'<button type="submit" class="btn small" name="map_source_action" value="{action}">{label}</button></form>')
