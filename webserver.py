"""Маленький веб-сервер внутри бота: отдаёт страницу карты (Telegram Mini App) для выбора адреса.

Страница статическая и никаких данных клиентов не хранит: результат уходит обратно в бота через Telegram
(WebApp.sendData). Порт задаётся переменной PORT, а публичный адрес — WEBAPP_URL.
"""
import asyncio
import logging

import map_stats
import os
from pathlib import Path

from aiohttp import web

import cabinet
import brand
from config import config
import db
import policy
import portal
import seo
import webchat
import webform
import contact
import siteleads

log = logging.getLogger(__name__)
WEBAPP_DIR = Path(__file__).parent / "webapp"


async def _map(request: web.Request) -> web.Response:
    # страница карты (мини-приложение выбора адреса); no-cache: после обновления бота клиенты сразу видят новую страницу
    return web.FileResponse(WEBAPP_DIR / "index.html", headers={"Cache-Control": "no-cache"})


async def _addr_js(request: web.Request) -> web.Response:
    """Общий скрипт подбора адреса для сайта и чата (подсказки, геопозиция, карта)."""
    return web.FileResponse(WEBAPP_DIR / "addr.js", headers={"Cache-Control": "no-cache"})


async def _index(request: web.Request) -> web.Response:
    """Главная страница публичного сайта."""
    import articles
    import homecards
    page = ((WEBAPP_DIR / "home.html").read_text(encoding="utf-8").replace("__BOT__", config.bot_username)
            .replace("__SERVICES__", await homecards.cards_html())
            .replace("__DESC__", seo.DESCRIPTION).replace("__SEO__", seo.head_tags(seo.base_url(request)))
            .replace("__FAQ__", articles.home_block() + seo.faq_html()).replace("__HEADER__", brand.public_header(None))
            .replace("__FOOTER__", brand.public_footer()))
    return web.Response(text=page, content_type="text/html", headers={"Cache-Control": "no-cache"})


async def _health(request: web.Request) -> web.Response:
    return web.Response(text="ok")


async def _database_ready() -> bool:
    conn = await db.get_conn()
    try:
        cursor = await conn.execute("SELECT 1")
        try:
            row = await cursor.fetchone()
            return row is not None and row[0] == 1
        finally:
            await cursor.close()
    finally:
        await conn.close()


async def _ready(request: web.Request) -> web.Response:
    try:
        ready = await asyncio.wait_for(_database_ready(), timeout=2)
    except Exception:
        log.warning("Проверка готовности не пройдена")
        ready = False
    if not ready:
        return web.Response(text="not ready", status=503)
    return web.Response(text="ok")


async def _policy(request: web.Request) -> web.Response:
    html = policy.render_html(policy.operator_from_env(os.environ))
    html = seo.inject_head(html, seo.base_url(request), "/policy",
                           "Политика обработки персональных данных сервиса «Зооконсьерж»: какие данные собираем, зачем и как храним.")
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-cache"})


async def _brand_css(request: web.Request) -> web.Response:
    # Браузер берёт стили из кэша сразу, а свежие подтягивает в фоне: на мобильной сети это экономит
    # круг до сервера (~0,2–0,6 с) на каждой странице. Изменения стиля доходят не позже чем через 10 минут.
    return web.Response(text=(WEBAPP_DIR / "brand.css").read_text(encoding="utf-8"), content_type="text/css",
                        headers={"Cache-Control": "public, max-age=600, stale-while-revalidate=604800"})


# Что сжимать: текст. Шрифты woff2, картинки png/webp/jpg уже сжаты — второй раз только тратит время.
_COMPRESSIBLE = ("text/", "application/javascript", "application/json", "application/manifest+json", "image/svg+xml")
_LONG_CACHE = ("/fonts/", "/images/", "/icons/", "/apple-touch-icon.png")
LONG_CACHE = "public, max-age=2592000"   # 30 дней: шрифты и картинки меняются редко


SEC_HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin",
               "X-Frame-Options": "SAMEORIGIN"}


@web.middleware
async def retired_assistant(request: web.Request, handler):
    from assistant_retirement import request_desk_link

    if request.path in {"/w", "/w/"} and request.method in {"GET", "HEAD"}:
        raise web.HTTPFound("/request-desk/", headers={"Cache-Control": "no-store"})
    if request.path == "/w" or request.path.startswith("/w/"):
        raise web.HTTPGone(headers={"Cache-Control": "no-store"})
    response = await handler(request)
    if request.path in {"/crm", "/crm/"} and type(response) is web.Response and response.status == 200:
        body = response.body
        if isinstance(body, bytes) and response.content_type == "text/html":
            response.body = request_desk_link(body)
    return response


@web.middleware
async def security_middleware(request: web.Request, handler):
    """Защитные заголовки на каждом ответе (и на страницах ошибок): запрет подмены типа, чужих рамок, утечки адреса."""
    try:
        resp = await handler(request)
    except web.HTTPException as e:
        for k, v in SEC_HEADERS.items():
            e.headers.setdefault(k, v)
        raise
    for k, v in SEC_HEADERS.items():
        resp.headers.setdefault(k, v)
    return resp


@web.middleware
async def home_recovery(request: web.Request, handler):
    """Serve the saved public homepage if the live homepage renderer fails."""
    if request.path != "/" or request.method not in {"GET", "HEAD"}:
        return await handler(request)
    try:
        response = await handler(request)
        if response.status < 500:
            return response
        log.error("Homepage handler returned %s", response.status)
    except web.HTTPException as exc:
        if exc.status < 500:
            raise
        log.exception("Homepage handler failed")
    except Exception:
        log.exception("Homepage handler failed")
    return web.FileResponse(Path(__file__).parent / "webapp" / "home-recovery.html",
                            headers={"Cache-Control": "no-store", "X-Home-Recovery": "1"})


@web.middleware
async def speed_middleware(request: web.Request, handler):
    """Сжатие gzip, долгий кэш для шрифтов и картинок, Server-Timing (время сервера видно в браузере)."""
    import time
    t0 = time.perf_counter()
    resp = await handler(request)
    dur = (time.perf_counter() - t0) * 1000
    try:
        resp.headers["Server-Timing"] = f"app;dur={dur:.1f}"
        if request.path.startswith(_LONG_CACHE) and "Cache-Control" not in resp.headers:
            resp.headers["Cache-Control"] = LONG_CACHE
        if (type(resp) is web.Response and resp.body is not None and len(resp.body) > 1024
                and "gzip" in request.headers.get("Accept-Encoding", "")
                and (resp.content_type or "").startswith(_COMPRESSIBLE) and "Content-Encoding" not in resp.headers):
            resp.enable_compression(web.ContentCoding.gzip)
    except (AttributeError, RuntimeError, TypeError):
        pass                                   # уже отправленные/потоковые ответы оставляем как есть
    return resp


async def _sw(request: web.Request) -> web.Response:
    """Служебный скрипт уведомлений: с корня сайта, чтобы работать и для /chat, и для /portal/bot."""
    return web.FileResponse(WEBAPP_DIR / "sw.js", headers={"Cache-Control": "no-cache",
                                                          "Content-Type": "application/javascript; charset=utf-8"})


async def _manifest_admin(request: web.Request) -> web.Response:
    """Приложение администратора на экране «Домой»: открывает портал."""
    return web.FileResponse(WEBAPP_DIR / "manifest-admin.webmanifest",
                            headers={"Cache-Control": "no-cache", "Content-Type": "application/manifest+json"})


async def _manifest(request: web.Request) -> web.Response:
    return web.FileResponse(WEBAPP_DIR / "manifest.webmanifest",
                            headers={"Cache-Control": "no-cache", "Content-Type": "application/manifest+json"})


async def _touch_icon(request: web.Request) -> web.Response:
    return web.FileResponse(WEBAPP_DIR / "icons" / "apple-touch-icon.png")


def make_app() -> web.Application:
    app = web.Application(middlewares=[security_middleware, map_stats.remember, home_recovery, speed_middleware, retired_assistant])
    app.router.add_get("/", _index)
    app.router.add_get("/map", _map)
    app.router.add_get("/addr.js", _addr_js)
    app.router.add_get("/healthz", _health)
    app.router.add_get("/readyz", _ready)
    app.router.add_get("/policy", _policy)
    app.router.add_get("/request", webform.get_form)
    app.router.add_get("/api/slots", webform.api_slots)
    app.router.add_post("/request", webform.post_form)
    app.router.add_get("/api/addr", webform.get_addr)
    app.router.add_post("/request/cancel/{rid}", webform.post_cancel)
    app.router.add_get("/contact", contact.get_page)
    app.router.add_post("/contact", contact.post_page)
    app.router.add_get("/contact/call", contact.call)
    app.router.add_post("/api/site-lead", siteleads.post_lead)
    webchat.setup(app)
    cabinet.setup(app)
    portal.setup(app)
    import request_desk
    request_desk.setup(app)
    seo.setup(app)
    import servicepages
    servicepages.setup(app)
    import articles
    articles.setup(app)
    import about
    about.setup(app)
    import citypages
    citypages.setup(app)
    import analytics
    analytics.setup(app)
    import phoneverify
    phoneverify.setup(app)
    import clientkeys
    clientkeys.setup(app)
    app.router.add_static("/vendor/", WEBAPP_DIR / "vendor", follow_symlinks=False)
    app.router.add_static("/fonts/", WEBAPP_DIR / "fonts", follow_symlinks=False)
    app.router.add_static("/images/", WEBAPP_DIR / "images", follow_symlinks=False)
    app.router.add_static("/icons/", WEBAPP_DIR / "icons", follow_symlinks=False)
    app.router.add_get("/brand.css", _brand_css)
    app.router.add_get("/manifest.webmanifest", _manifest)
    app.router.add_get("/sw.js", _sw)
    app.router.add_get("/manifest-admin.webmanifest", _manifest_admin)
    app.router.add_get("/apple-touch-icon.png", _touch_icon)  # iOS ищет иконку и по этому адресу  # add_static не выходит из папки
    return app


async def start(port: int, bot=None, dp=None) -> web.AppRunner:
    app = make_app()
    app["dp"] = dp
    app["bot"] = bot  # веб-заявки уведомляют админа через бота
    from assistant_retirement import disable_worker
    disable_worker(app.cleanup_ctx)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    log.info("Веб-сервер карты запущен на порту %s", port)
    return runner
