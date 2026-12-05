from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tests.test_analytics import run
from tests.test_article_funnel import FORM

import db
import map_stats
import webchat
import webform


class MapStatsTest(TestCase):
    def test_paid_entry_and_manually_marked_order(self):
        async def scenario(client):
            start = await client.get("/request?utm_source=2gis&utm_medium=paid_maps")
            self.assertEqual(start.cookies[map_stats.COOKIE].value, "2gis_paid")
            with patch.object(webform, "check_addresses"):
                accepted = await client.post("/request", data=FORM)
            self.assertIn("Заявка принята", await accepted.text())
            lead = await db.fetch_one("SELECT id, service_id, web_uid, map_source FROM web_requests")
            self.assertEqual(lead["map_source"], "2gis_paid")
            owner = await db.fetch_one("SELECT id FROM users WHERE tg_id=?", (lead["web_uid"],))
            for linked in (True, False):
                oid = await db.execute(
                    "INSERT INTO orders (user_id, service_id, start_at, status, map_source) "
                    "VALUES (?,?,datetime('now'),'completed','2gis')", (owner["id"], lead["service_id"]))
                if linked:
                    await db.execute("UPDATE web_requests SET order_id=? WHERE id=?", (oid, lead["id"]))
            start, end = "2000-01-01", "2099-12-31"
            row = await map_stats.totals(start, end)
            self.assertEqual((row["requests"], row["completed"], row["paid_completed"]), (1, 2, 1))
            self.assertEqual((await map_stats.totals("2000-01-01", "2000-01-01"))["completed"], 0)

            client.session.cookie_jar.update_cookies({webchat.ADMIN_COOKIE: await webchat.new_session(111)})
            await client.post("/portal/analytics/2gis", data={"start": start, "end": end, "spend": "2400"})
            report = await (await client.get("/portal/analytics")).text()
            self.assertIn("2ГИС — заявки, заказы и стоимость", report)
            self.assertIn("1,200.00 ₽", report)
            self.assertIn("2,400.00 ₽", report)

        with TemporaryDirectory() as directory:
            isolated = replace(db.config, db_path=str(Path(directory) / "maps.db"))
            with patch.object(db, "config", isolated), patch.object(webform, "RATE", {}):
                run(scenario)
