"""Переход из статьи → сохранённая заявка → связанный заказ."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tests.test_analytics import post, run

import analytics
import article_funnel
import db
import webchat
import webform

ARTICLE = "/stati/poisk-zapaha-s-sobakoy-doma"
YANDEX_SID = "1111111111111111"
GOOGLE_SID = "2222222222222222"
FORM = {
    "service_id": "1", "name": "Анна", "phone": "8 900 777-88-99", "address": "Москва, ул. Ленина, 1",
    "when": "завтра в 10:00", "pet": "Дымок", "consent": "on", "analytics_sid": YANDEX_SID,
}


class ArticleFunnelTest(TestCase):
    def test_dashboard_links_real_requests_and_orders_to_the_first_article(self):
        async def scenario(client):
            for sid, events in (
                (YANDEX_SID, [{"t": "pv", "p": ARTICLE, "r": "yandex.ru", "f": True},
                              {"t": "pv", "p": "/request"}, {"t": "pv", "p": "/request"}]),
                (GOOGLE_SID, [{"t": "pv", "p": ARTICLE, "r": "google.com"},
                              {"t": "submit", "p": "/request"}]),
                ("3333333333333333", [{"t": "pv", "p": "/", "r": "yandex.ru"},
                                      {"t": "pv", "p": ARTICLE}]),
            ):
                self.assertEqual((await post(client, events, s=sid)).status, 204)

            with patch.object(webform, "check_addresses"):
                invalid = await client.post("/request", data={**FORM, "phone": ""})
                self.assertEqual(invalid.status, 400)
                for nonce in ("funnel-test-first", "funnel-test-second", "funnel-test-second"):
                    sent = await client.post("/request", data={**FORM, "nonce": nonce})
                    self.assertIn("Заявка принята", await sent.text())
            linked = await db.fetch_all("SELECT request_id FROM article_request_sessions ORDER BY request_id")
            self.assertEqual(len(linked), 2)
            who = await db.fetch_one(
                "SELECT u.id, r.service_id FROM web_requests r JOIN users u ON u.tg_id=r.web_uid WHERE r.id=?",
                (linked[0]["request_id"],),
            )
            for linked_row, status in zip(linked, ("completed", "cancelled")):
                order_id = await db.execute(
                    "INSERT INTO orders (user_id, service_id, status, start_at) VALUES (?, ?, ?, datetime('now'))",
                    (who["id"], who["service_id"], status),
                )
                await db.execute("UPDATE web_requests SET order_id=? WHERE id=?", (order_id, linked_row["request_id"]))

            results = await article_funnel.collect(analytics.since_for("7"), "")
            self.assertEqual(len(results), 2)
            yandex, google = results
            self.assertEqual(yandex["channel"], "yandex")
            self.assertEqual([yandex[key] for key in ("visits", "opened", "measured", "converted", "requests",
                                                      "orders", "completed", "cancelled")], [1, 1, 1, 1, 2, 2, 1, 1])
            self.assertEqual((google["channel"], google["visits"], google["measured"], google["requests"]), ("google", 1, 0, 0))

            uri = "/portal/analytics?channel=yandex"
            self.assertNotIn("Что принесли статьи", await (await client.get(uri)).text())
            client.session.cookie_jar.update_cookies({webchat.ADMIN_COOKIE: await webchat.new_session(111)})
            dashboard = await (await client.get(uri)).text()
            self.assertIn("Что принесли статьи", dashboard)
            self.assertIn(ARTICLE, dashboard)
            self.assertIn("100.0 %", dashboard)
            with patch.object(article_funnel, "enabled", return_value=False):
                self.assertNotIn("Что принесли статьи", await (await client.get(uri)).text())
        with TemporaryDirectory() as directory:
            isolated = replace(db.config, db_path=str(Path(directory) / "funnel.db"))
            with patch.object(db, "config", isolated), patch.object(webform, "RATE", {}), patch.object(webform, "SEEN", {}):
                run(scenario)
