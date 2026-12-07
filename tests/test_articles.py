"""Статьи для сайта: полезные тексты под поисковые запросы владельцев питомцев."""
import os
import re
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("BOT_TOKEN", "1:x")
os.environ.setdefault("ADMIN_IDS", "111")
os.environ["DB_PATH"] = "/tmp/zoobot_articles_test.db"

import article_edition
import articles  # noqa: E402
import seo  # noqa: E402
import webserver  # noqa: E402

SLUGS = ("/stati/kak-gulyat-s-sobakoi-v-moroz", "/stati/chto-vzyat-s-soboi-na-perederzhku", "/stati/dogovor-perederzhki-chto-v-nem", "/stati/kak-priuchit-sobaku-k-perenoske", "/stati/sobaku-ukachivaet-v-mashine", "/stati/koshka-posle-perederzhki", "/stati/koshka-i-novogodnyaya-elka", "/stati/poteryalas-sobaka-chto-delat", "/stati/kak-priuchit-sobaku-k-namordniku", "/stati/kak-vybrat-gruming-salon", "/stati/kot-metit-territoriyu", "/stati/shchenok-gryzet-vse", "/stati/skolko-stoit-soderzhanie-koshki", "/stati/sobaka-prygaet-na-gostej", "/stati/sobaka-voruet-so-stola", "/stati/kak-podstrich-kogti-sobake", "/stati/koshka-boitsya-veterinara", "/stati/pervyj-vizit-shchenka-k-veterinaru", "/stati/zootaksi-v-aeroport", "/stati/kak-peredat-klyuchi-sitteru", "/stati/koshka-ne-hodit-v-lotok", "/stati/pereezd-s-sobakoj", "/stati/sobaka-i-rebenok", "/stati/sobaka-podbiraet-s-zemli", "/stati/s-kem-ostavit-homyaka-ili-popugaya", "/stati/kamera-dlya-nablyudeniya-za-pitomcem", "/stati/kak-chasto-kupat-koshku", "/stati/sobaka-laet-doma", "/stati/kot-deret-mebel", "/stati/kak-priuchit-shchenka-k-pelenke", "/stati/shchenok-skulit-nochyu", "/stati/kak-chasto-kupat-sobaku", "/stati/skolko-stoit-soderzhanie-sobaki", "/stati/sobaka-ne-est-na-perederzhke", "/stati/odezhda-dlya-sobaki-zimoj", "/stati/uhod-za-pozhiloj-sobakoj", "/stati/kak-podruzhit-koshku-i-sobaku", "/stati/uhod-za-pozhiloj-koshkoj", "/stati/shchenok-v-novom-dome", "/stati/kotenok-v-novom-dome", "/stati/kak-otuchit-sobaku-tyanut-povodok", "/stati/kak-vybrat-zoonyanyu-dlya-koshki", "/stati/pereezd-s-koshkoj-v-novuyu-kvartiru", "/stati/kogda-mozhno-gulyat-so-shchenkom", "/stati/kak-perevozit-sobaku-v-mashine", "/stati/kak-vybrat-dogsittera", "/stati/kak-vybrat-perenosku-dlya-koshki", "/stati/kot-oret-po-nocham", "/stati/kak-perevezti-sobaku-v-poezde-i-samolete", "/stati/kak-perevezti-koshku", "/stati/kak-podgotovit-sobaku-k-perederzhke", "/stati/sobaka-boitsya-salyuta", "/stati/sobaka-zimoj-reagenty-lapy", "/stati/skolko-stoit-zoonyanya", "/stati/skolko-stoit-vygul-sobaki", "/stati/mozhno-li-ostavit-koshku-odnu-doma", "/stati/sobaka-ne-ostaetsya-doma-odna", "/stati/zoogostinica-ili-perederzhka-doma", "/stati/zootaksi-dlya-sobak-i-koshek", "/stati/skolko-stoit-perederzhka-sobaki-i-koshki", "/stati/s-kem-ostavit-pitomca-na-novogodnie-prazdniki", "/stati/kak-vybrat-peredergku", "/stati/skolko-gulyat-s-sobakoi", "/stati/kak-podgotovit-koshku-k-otezdu")


class Articles(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from aiohttp.test_utils import TestClient, TestServer
        self.client = TestClient(TestServer(webserver.make_app()))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def test_every_article_opens_and_is_indexable(self):
        for path in articles.ARTICLES:
            r = await self.client.get(path)
            t = await r.text()
            self.assertEqual(r.status, 200, path)
            self.assertNotIn("noindex", r.headers.get("X-Robots-Tag", ""), path)
            self.assertRegex(t, r"<title>[^<]{20,}</title>", path)
            self.assertIn('rel="canonical"', t, path)
            self.assertRegex(t, r'<meta name="description" content="[^"]{60,}"', path)
            self.assertEqual(len(re.findall(r"<h1[ >]", t)), 1, path)
            self.assertGreaterEqual(len(re.findall(r"<h2[ >]", t)), 3, path)
            self.assertIn('"@type": "Article"', t, path)
            self.assertIn('href="/request"', t, path)
            self.assertIn('class="site-header"', t, path)
            self.assertIn('class="site-footer"', t, path)

    async def test_articles_link_to_a_service_page_and_name_the_region(self):
        for path in articles.ARTICLES:
            t = (await (await self.client.get(path)).text())
            self.assertRegex(t, r'href="/(vygul-sobak|zoonyanya|peredergka|zootaksi)"', path)
            self.assertIn("Московской области", t, path)
            self.assertNotIn("в химках", t.lower(), path)

    async def test_index_lists_all_and_everything_is_in_sitemap(self):
        r = await self.client.get("/stati")
        t = await r.text()
        self.assertEqual(r.status, 200)
        for path in articles.ARTICLES:
            self.assertIn(f'href="{path}"', t)
        x = await (await self.client.get("/sitemap.xml")).text()
        for path in ("/stati", *articles.ARTICLES):
            self.assertIn(path, seo.PUBLIC_PAGES)
            self.assertIn(path + "</loc>", x)

    async def test_archive_groups_articles_and_filters_by_topic(self):
        today = max(date.fromisoformat(article.get("published", articles.PUBLISHED))
                    for article in articles.ARTICLES.values())
        archive = article_edition.render_index("https://zoo.example", today=today)
        dates = re.findall(r'<time datetime="([^"]+)">', archive)
        self.assertEqual(len(dates), len(articles.ARTICLES))
        self.assertEqual(dates, sorted(dates, reverse=True))
        expected_fresh = sum(
            0 <= (today - date.fromisoformat(article.get("published", articles.PUBLISHED))).days < 3
            for article in articles.ARTICLES.values()
        )
        self.assertEqual(archive.count('class="editorial-fresh"'), expected_fresh)
        self.assertIn("Свежие публикации", archive)
        self.assertIn("Ноябрь 2026", archive)
        self.assertNotIn("..</p>", archive)

        for topic, (_, services) in article_edition.TOPICS.items():
            r = await self.client.get(f"/stati?topic={topic}")
            body = await r.text()
            self.assertIn(f'href="/stati?topic={topic}" aria-current="true"', body)
            self.assertRegex(body, r'rel="canonical" href="[^"]+/stati"')
            for path, article in articles.ARTICLES.items():
                self.assertEqual(f'href="{path}"' in body, article["service"] in services, path)
        self.assertEqual((await self.client.get("/stati?topic=invalid", allow_redirects=False)).status, 302)

    def test_article_moves_to_archive_after_three_calendar_days(self):
        from unittest.mock import patch

        old_path = "/stati/earlier"
        new_path = "/stati/latest"
        earlier = {"published": "2026-12-04", "service": "/zootaksi", "h1": "Первая статья", "lead": "Описание"}
        latest = {**earlier, "published": "2026-12-06", "h1": "Следующая статья"}
        self.assertFalse(article_edition._is_fresh(earlier["published"], date(2026, 12, 3)))

        with patch.dict(articles.ARTICLES, {old_path: earlier, new_path: latest}, clear=True):
            for day in (4, 5, 6):
                with self.subTest(day=day):
                    page = article_edition.render_index("https://zoo.example", today=date(2026, 12, day))
                    self.assertIn(f'href="{old_path}"', page.split('<section class="editorial-archive"')[0])
                    self.assertEqual(page.count('class="editorial-fresh"'), 2 if day == 6 else 1)

            page = article_edition.render_index("https://zoo.example", today=date(2026, 12, 7))
            fresh, archive = page.split('<section class="editorial-archive"', 1)
            self.assertIn(f'href="{new_path}"', fresh)
            self.assertNotIn(f'href="{old_path}"', fresh)
            self.assertIn(f'href="{old_path}"', archive)
            self.assertNotIn('class="editorial-fresh"', archive)

            page = article_edition.render_index("https://zoo.example", today=date(2026, 12, 9))
            self.assertNotIn('<section class="editorial-recent"', page)
            self.assertIn('<h2 id="archive-title">Архив</h2>', page)
            self.assertLess(page.index(f'href="{new_path}"'), page.index(f'href="{old_path}"'))

    async def test_edition_off_and_failed_import_keep_original_pages(self):
        from unittest.mock import patch
        path = next(iter(articles.LOCAL_GUIDES))
        scenarios = (
            (patch.dict(os.environ, ARTICLE_EDITION="0"), "disabled"),
            (patch("articles.Path.exists", return_value=True), "disabled"),
            (patch.dict(sys.modules, article_edition=None), "fallback"),
        )
        for switch, expected in scenarios:
            with switch:
                for url, marker in (("/stati", '<div class="list">'), (path, '<p class="dates">'),
                                    ("/", 'href="/request"'), ("/request", "<form")):
                    response = await self.client.get(url)
                    self.assertEqual(response.status, 200, url)
                    self.assertIn(marker, await response.text(), url)
                    self.assertEqual(response.headers.get("X-Article-Edition"),
                                     expected if url.startswith("/stati") else None)
        self.assertEqual((await self.client.get("/stati")).headers["X-Article-Edition"], "editorial")
        self.assertIn('rel="author"', await (await self.client.get(path)).text())

    async def test_home_links_to_articles(self):
        self.assertIn('href="/stati"', await (await self.client.get("/")).text())

    async def test_care_guides_have_specific_links_and_no_empty_faq(self):
        self.assertEqual(len(articles.CARE_GUIDES), 40)
        for path, article in articles.CARE_GUIDES.items():
            with self.subTest(path=path):
                t = await (await self.client.get(path + "?utm_source=telegraph&utm_content=e01")).text()
                self.assertIn(f'<a class="way site" href="/request">{articles._e(article["cta_text"])}</a>', t)
                self.assertNotIn('"@type": "FAQPage"', t)
                self.assertNotIn("utm_source=", t)
                for related in article["related"]:
                    self.assertIn(f'href="{related}"', t)

    async def test_unknown_article_404_and_no_false_promises_or_medical_claims(self):
        self.assertEqual((await self.client.get("/stati/net-takoi")).status, 404)
        for a in articles.ARTICLES.values():
            body = (a["title"] + a["lead"] + " ".join(s.get("body", s.get("markup", "")) for s in a["sections"])).lower()
            for bad in ("круглосуточно", "гарантируем", "лицензи", "дешевле всех", "вылечит", "лечение"):
                self.assertNotIn(bad, body, a["title"])

    async def test_audit_blocks_faq_dates_help_and_crosslinks(self):
        for path in SLUGS:
            t = await (await self.client.get(path)).text()
            self.assertIn('"@type": "FAQPage"', t, path)
            self.assertIn("Частые вопросы", t, path)
            self.assertIn("Как мы можем помочь", t, path)
            self.assertIn("Редакция «Зооконсьержа»", t, path)
            self.assertIn("Опубликовано <time", t, path)
            article = articles.ARTICLES[path]
            has_update = article.get("updated", "") > article_edition._published(article)
            self.assertEqual("Обновлено <time" in t, has_update, path)
            self.assertEqual('"dateModified": "' in t, has_update, path)
            for other in SLUGS:
                if other != path:
                    self.assertIn(f'href="{other}"', t, path)

    async def test_service_pages_link_back_to_their_articles(self):
        for path, a in articles.ARTICLES.items():
            t = await (await self.client.get(a["service"])).text()
            self.assertIn("Полезно почитать", t)
            self.assertIn(f'href="{path}"', t)

    async def test_titles_are_unique(self):
        titles = [a["title"] for a in articles.ARTICLES.values()]
        self.assertEqual(len(titles), len(set(titles)))

    async def test_price_article_fills_live_prices_and_has_rich_blocks(self):
        import db
        await db.init_db()
        path = "/stati/skolko-stoit-perederzhka-sobaki-i-koshki"
        r = await self.client.get(path)
        t = await r.text()
        self.assertEqual(r.status, 200)
        self.assertNotIn("{{", t)
        prices = await articles.current_prices()
        self.assertIn(articles.rub(prices["boarding_home"]).replace(" ", "\u00a0"), t)
        self.assertIn(articles.rub(prices["boarding_home"] * 11).replace(" ", "\u00a0"), t)
        self.assertIn("<table>", t)
        self.assertGreaterEqual(t.count("<h3>"), 6)
        self.assertGreaterEqual(t.count('<img src="/images/stati/'), 2)
        self.assertNotIn('alt=""', t)
        self.assertGreaterEqual(t.count('href="/request"'), 2)  # заявка в середине и в конце
        self.assertIn("Источники", t)
        self.assertGreaterEqual(t.count("<summary>"), 5)
        title = articles.ARTICLES[path]["title"]
        self.assertLessEqual(len(title), 60)
        self.assertLessEqual(len(articles.ARTICLES[path]["description"]), 155)
        for src in articles.ARTICLES[path]["images"]:
            img = await self.client.get(src)
            self.assertEqual(img.status, 200, src)

    def test_fill_prices_without_data_leaves_no_braces(self):
        self.assertEqual(articles.fill_prices("от {{boarding_home}}", {}), "от по запросу")
        self.assertEqual(articles.fill_prices("{{x_x2}}", {"x": 1000}), "2\u00a0000\u00a0₽")

    async def test_zootaksi_article_shows_live_taxi_price(self):
        import db
        await db.init_db()
        t = await (await self.client.get("/stati/zootaksi-dlya-sobak-i-koshek")).text()
        prices = await articles.current_prices()
        self.assertIn(articles.rub(prices["taxi"]).replace(" ", "\u00a0"), t)
        self.assertNotIn("{{", t)
        self.assertIn('href="/zootaksi"', t)

    async def test_about_page_is_public_linked_and_honest(self):
        r = await self.client.get("/o-nas")
        t = await r.text()
        self.assertEqual(r.status, 200)
        self.assertIn('"@type": "LocalBusiness"', t)
        self.assertIn('href="/policy"', t)
        self.assertIn("/o-nas", seo.PUBLIC_PAGES)
        self.assertIn('href="/o-nas"', await (await self.client.get("/stati")).text())  # ссылка в подвале
        for bad in ("гарантируем", "лицензи", "застрахован", "отзыв"):
            self.assertNotIn(bad, t.lower())

    async def test_cat_and_dog_boarding_pages(self):
        import db
        await db.init_db()
        prices = await articles.current_prices()
        for path in ("/peredergka-sobak", "/peredergka-koshek"):
            r = await self.client.get(path)
            t = await r.text()
            self.assertEqual(r.status, 200, path)
            self.assertNotIn("{{", t, path)
            self.assertIn(articles.rub(prices["boarding_hotel"]).replace(" ", "\u00a0"), t, path)
            self.assertIn('"@type": "FAQPage"', t, path)
            self.assertIn("/stati/skolko-stoit-perederzhka-sobaki-i-koshki", t, path)  # статья о ценах
            self.assertNotIn(f'href="{path}/', t, path)  # нет ссылок на несуществующие городские подстраницы
            self.assertIn(path, seo.PUBLIC_PAGES)
            self.assertEqual(len(re.findall(r"<h1[ >]", t)), 1, path)
        parent = await (await self.client.get("/peredergka")).text()
        self.assertIn('href="/peredergka-sobak"', parent)
        self.assertIn('href="/peredergka-koshek"', parent)

    def test_site_texts_follow_positioning(self):
        """positioning.md: фотоотчёт не обещаем, «проверенные» без конкретики не пишем."""
        import about
        import servicepages
        text = (about.render("https://x") + str(servicepages.PAGES)
                + " ".join(str(a.get("help", "")) + str(a.get("sections", "")) for a in articles.ARTICLES.values()))
        for bad in ("фотоотчёты", "присылает фото.", "проверенных специалист", "короткий отчёт с фото"):
            self.assertNotIn(bad, text)

    async def test_home_links_to_top_articles(self):
        t = await (await self.client.get("/")).text()
        self.assertIn("Полезные статьи", t)
        for p in articles.HOME_PICKS:
            self.assertIn(p, articles.ARTICLES)
            self.assertIn(f'href="{p}"', t)


if __name__ == "__main__":
    unittest.main()
