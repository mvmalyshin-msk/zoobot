import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer

import request_desk
import webserver
from request_desk_store import BetaStore


class Beta(unittest.IsolatedAsyncioTestCase):
    async def test_staged_paths_and_permissions(self):
        with tempfile.TemporaryDirectory() as folder:
            store = BetaStore(Path(folder) / "beta.sqlite3")
            with patch.object(request_desk, "store", return_value=store), patch.object(
                    request_desk.portal, "_admin", new_callable=AsyncMock) as admin:
                admin.return_value = None
                async with TestClient(TestServer(webserver.make_app())) as client:
                    form = await client.get("/request-desk/beta.html")
                    self.assertIn("Код приглашения", await form.text())
                    self.assertEqual((await client.get("/request-desk/desk.js")).status, 200)
                    self.assertEqual((await client.get("/request-desk/api/requests")).status, 403)
                    self.assertEqual((await client.post("/request-desk/api/register",
                        json={"name":"Тест", "invite":"wrong"})).status, 403)

                    response = await client.post("/request-desk/api/register",
                        json={"name":"Тест", "invite":store.invitation()})
                    self.assertEqual(response.status, 201)
                    cookie = response.cookies["request_desk_beta"].value
                    self.assertTrue(response.cookies["request_desk_beta"]["secure"])
                    order = {"nonce":"one", "service":"Зооняня", "pet":"Кошка",
                             "area":"Сокол", "schedule":"15 декабря", "care":"Кормление"}
                    headers = {"Cookie":"request_desk_beta=" + cookie}
                    for _ in range(2):
                        response = await client.post("/request-desk/api/requests", json=order, headers=headers)
                        self.assertEqual(await response.json(), {"id":1})

                    admin.return_value = 1
                    with patch.object(request_desk.portal, "_new_count", AsyncMock(return_value=0)), patch(
                            "analytics.mark_owner", AsyncMock()):
                        response = await client.get("/request-desk/")
                        self.assertIn("Закрытая бета", await response.text())
                    response = await client.get("/request-desk/api/requests")
                    self.assertEqual(len(await response.json()), 1)
                    payload = {"id":1, "revision":0, "workspace":{"approved":True}}
                    self.assertEqual((await client.post("/request-desk/api/workspace", json=payload)).status, 200)
                    self.assertEqual((await client.post("/request-desk/api/workspace", json=payload)).status, 409)
                    self.assertEqual((await client.post("/request-desk/api/draft-ai", json={})).status, 503)
                    source = [{"id":18, "service":"Зооняня", "place":"Сокол", "schedule":"вечер"}]
                    with patch.object(request_desk.db, "fetch_all", AsyncMock(return_value=source)):
                        response = await client.get("/request-desk/api/site-inbox")
                        self.assertEqual(await response.json(), source)
                    candidates = [
                        {"id":7, "name":"Анна", "services":"sitter", "districts":"Сокол, Аэропорт", "rate_type":"fixed", "rate_value":800},
                        {"id":8, "name":"Борис", "services":"walk", "districts":"Сокол", "rate_type":"fixed", "rate_value":900},
                        {"id":9, "name":"Вера", "services":"sitter", "districts":"Алтуфьево", "rate_type":"percent", "rate_value":70},
                    ]
                    with patch.object(request_desk.db, "fetch_all", AsyncMock(return_value=candidates)):
                        response = await client.get("/request-desk/api/providers?category=sitter&place=Сокол")
                        self.assertEqual(response.status, 200)
                        self.assertEqual([x["id"] for x in await response.json()], [7])
                    admin.return_value = None
                    self.assertEqual((await client.get("/request-desk/api/site-inbox")).status, 403)
                    self.assertEqual((await client.get("/request-desk/api/providers")).status, 403)
