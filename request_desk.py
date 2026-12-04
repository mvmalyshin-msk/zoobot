"""Isolated admin beta for request intake and review."""
import asyncio
import hmac
from pathlib import Path

from aiohttp import web

from config import config
import db
import portal
from request_desk_store import BetaStore

ROOT = Path(__file__).parent / "webapp" / "request-desk"
FIELDS = {"nonce": 64, "service": 120, "pet": 120, "area": 100, "schedule": 160, "care": 1200}


def store():
    return BetaStore(Path(config.db_path).with_name("request_desk_beta.sqlite3"))


async def call(method, *args):
    return await asyncio.to_thread(lambda: getattr(store(), method)(*args))


async def json_fields(request, limits):
    if request.content_type != "application/json" or not portal._same_origin(request):
        raise web.HTTPForbidden()
    if request.content_length is None or request.content_length > 64000:
        raise web.HTTPRequestEntityTooLarge(max_size=64000, actual_size=request.content_length or 0)
    try:
        row = await request.json()
        values = [row[key].strip() for key in limits]
        if any(not 0 < len(value) <= limit for value, limit in zip(values, limits.values())):
            raise ValueError
        return values
    except (ValueError, KeyError, TypeError, AttributeError):
        raise web.HTTPBadRequest()


def reply(data, status=200):
    return web.json_response(data, status=status, headers={"Cache-Control": "no-store"})


@portal.admin_page
async def admin_page(request, uid):
    return web.FileResponse(ROOT / "index.html", headers={"Cache-Control": "no-store"})


async def client_page(request):
    return web.FileResponse(ROOT / "beta.html")


async def asset(request):
    return web.FileResponse(ROOT / request.match_info["asset"])


async def register(request):
    name, invite = await json_fields(request, {"name": 80, "invite": 128})
    code = await call("invitation")
    if not hmac.compare_digest(invite.encode(), code.encode()):
        return reply({"error": "Код приглашения не подходит."}, 403)
    token = await call("register", name)
    response = reply({"ok": True}, 201)
    response.set_cookie("request_desk_beta", token, path="/request-desk/api/", httponly=True,
                        secure=True, samesite="Strict", max_age=86400)
    return response


async def submit(request):
    fields = await json_fields(request, FIELDS)
    try:
        request_id = await call("add_request", request.cookies.get("request_desk_beta", ""), fields)
    except PermissionError:
        return reply({"error": "Сначала зарегистрируйтесь."}, 403)
    return reply({"id": request_id}, 201)


async def site_inbox():
    return await db.fetch_all("""
        SELECT w.id, coalesce(s.name, 'Услуга уточняется') AS service,
               w.address AS place, w.when_text AS schedule
        FROM web_requests w LEFT JOIN services s ON s.id=w.service_id
        WHERE w.status IN ('new', 'contacted') ORDER BY w.id DESC LIMIT 50
    """)


async def matching_providers(category, place):
    if category not in {"walk", "sitter", "boarding", "taxi"} or not place or len(place) > 200:
        return []
    entries = await db.fetch_all("""
        SELECT id, name, services, districts, rate_type, rate_value
        FROM executors WHERE active=1 ORDER BY name, id LIMIT 500
    """)
    location = " ".join(place.casefold().replace("ё", "е").split())
    matched = []
    for row in entries:
        services = {part.strip() for part in (row["services"] or "").split(",")}
        districts = [part.strip() for part in (row["districts"] or "").split(",") if part.strip()]
        areas = [part for part in districts if part.casefold().replace("ё", "е") in location]
        if category not in services or not areas:
            continue
        matched.append({"id": row["id"], "name": row["name"], "area": ", ".join(areas),
                        "rate": row["rate_value"] if row["rate_type"] == "fixed" else None})
    return matched[:30]


async def admin_api(request):
    if not await portal._admin(request) or not portal._same_origin(request):
        return reply({"error": "Войдите как администратор."}, 403)
    action = request.match_info["action"]
    if request.method == "GET" and action == "invitation":
        return reply({"code": await call("invitation")})
    if request.method == "GET" and action == "requests":
        return reply(await call("list_requests"))
    if request.method == "GET" and action == "site-inbox":
        return reply(await site_inbox())
    if request.method == "GET" and action == "providers":
        return reply(await matching_providers(request.query.get("category", ""), request.query.get("place", "")))
    if request.method == "GET" and action == "market-bands":
        return reply([{"tier": tier, "count": 0, "range": None} for tier in ("Эконом", "Комфорт", "Профессиональный")])
    if request.method == "POST" and action == "draft-ai":
        return reply({"error": "Модель на Амвере пока не подключена. Доступен ручной черновик."}, 503)
    if request.method == "POST" and action == "workspace":
        if request.content_type != "application/json" or not 0 < (request.content_length or 0) <= 64000:
            return reply({"error": "Проверьте размер и формат карточки."}, 400)
        try:
            row = await request.json()
            rid, revision, payload = row["id"], row["revision"], row["workspace"]
            if type(rid) is not int or type(revision) is not int or not isinstance(payload, dict):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return reply({"error": "Проверьте данные карточки."}, 400)
        try:
            version = await call("save_workspace", rid, revision, payload)
        except KeyError:
            return reply({"error": "Заявка не найдена."}, 404)
        return reply({"revision": version}) if version is not None else reply(
            {"error": "Карточка изменилась в другом окне. Обновите заявку."}, 409)
    if request.method == "POST" and action == "import":
        raw_id, = await json_fields(request, {"id": 20})
        if not raw_id.isascii() or not raw_id.isdecimal():
            return reply({"error": "Укажите номер заявки с сайта."}, 400)
        record = await db.fetch_one("""
            SELECT w.name, COALESCE(s.name,'Услуга уточняется') AS service, w.pet,
                   w.address AS area, w.when_text AS schedule, w.comment AS care
            FROM web_requests w LEFT JOIN services s ON s.id=w.service_id WHERE w.id=?
        """, (int(raw_id),))
        if record is None:
            return reply({"error": "Заявка с сайта не найдена."}, 404)
        ident = await call("import_request", "site", int(raw_id),
                           [record[key] for key in ("name", "service", "pet", "area", "schedule", "care")])
        return reply({"id": ident}, 201)
    return reply({"error": "Маршрут не найден."}, 404)


def setup(app):
    app.router.add_get("/request-desk/", admin_page)
    app.router.add_get("/request-desk/beta.html", client_page)
    app.router.add_get(r"/request-desk/{asset:desk\.css|desk\.js|beta\.js|ai\.js|intake\.js|tools\.js}", asset)
    app.router.add_post("/request-desk/api/register", register)
    app.router.add_post("/request-desk/api/requests", submit)
    app.router.add_route("*", "/request-desk/api/{action}", admin_api)
