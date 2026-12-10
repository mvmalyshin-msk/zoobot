"""Оформление рубрики. Загружается только при открытии /stati и материалов."""
from datetime import date, datetime
from itertools import groupby
from zoneinfo import ZoneInfo

from aiohttp import web

import brand
from articles import ARTICLES, BASE, PUBLISHED, _e, _head, _ru_date, render_article

EDITORIAL_AUTHOR = "Редакция «Зооконсьержа»"
MOSCOW = ZoneInfo("Europe/Moscow")
FRESH_DAYS = 3
TOPICS = {
    "care": ("Зооняня и уход дома", ("/zoonyanya",)),
    "walk": ("Выгул собак", ("/vygul-sobak",)),
    "boarding": ("Передержка", ("/peredergka", "/peredergka-sobak", "/peredergka-koshek")),
    "transport": ("Поездки с питомцем", ("/zootaksi",)),
}

_MONTH_NAMES = ("Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август",
                "Сентябрь", "Октябрь", "Ноябрь", "Декабрь")


def _published(article: dict) -> str:
    return article.get("published", PUBLISHED)


def _article_order() -> list[tuple[str, dict]]:
    return sorted(ARTICLES.items(), key=lambda item: _published(item[1]), reverse=True)


def _is_fresh(published: str, today: date) -> bool:
    return 0 <= (today - date.fromisoformat(published)).days < FRESH_DAYS


def _time(iso: str) -> str:
    return f'<time datetime="{_e(iso)}">{_ru_date(iso)}</time>'


def _topic(article: dict) -> str:
    if article.get("topic"):
        return article["topic"]
    return next((name for name, services in TOPICS.values() if article["service"] in services), "Уход за питомцами")


def _article_meta(article: dict, *, fresh: bool) -> str:
    published = _published(article)
    badge = '<span class="editorial-fresh">Новое</span>' if fresh else ""
    return (f'<p class="editorial-meta"><span>{_e(_topic(article))}</span>{_time(published)}{badge}</p>')


ARTICLE_CSS = """
@font-face{font-family:"Golos Text";src:url(/fonts/golos-cyrillic.woff2) format("woff2");font-weight:400 800;font-display:swap;unicode-range:U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116}
@font-face{font-family:"Golos Text";src:url(/fonts/golos-latin.woff2) format("woff2");font-weight:400 800;font-display:swap;unicode-range:U+0000-00FF,U+2000-206F,U+2191,U+2193}
:root{--font:"Golos Text","PT Sans",system-ui,sans-serif}
body{background:linear-gradient(180deg,var(--peach),var(--cream)) top/100% 420px no-repeat,var(--cream)}
.site-header .wordmark,.site-footer .wordmark{font-weight:720;letter-spacing:-.032em}
.site-header .wordmark-color{color:#963a2d}
.site-footer .wordmark-color{color:#f4a290}
.art>h1{font-weight:750;letter-spacing:-.04em}
.art .help{background:#fce8dd}
.art .help .btn{margin-top:8px;color:#291511}
.editorial-recent-list,.editorial-archive-list{list-style:none;padding:0;margin:0}
.editorial-recent-list a,.editorial-archive-list a{color:var(--ink);font-weight:700;text-decoration:none;text-underline-offset:3px}
.editorial-recent-list a:hover,.editorial-archive-list a:hover{color:#8f493b;text-decoration:underline}
.editorial-meta{display:flex;flex-wrap:wrap;align-items:baseline;gap:3px 12px;color:var(--mute);font-size:.84rem;margin:0 0 6px}
.editorial-meta time{white-space:nowrap}
.editorial-fresh{padding:1px 8px;border-radius:var(--pill);background:#f7e5d7;color:#874637;font-weight:700}
main.editorial-index{max-width:1000px}
.editorial-index h1{font-size:clamp(2rem,4.7vw,3.05rem);line-height:1.08;letter-spacing:-.025em;margin:8px 0 10px}
.editorial-intro{color:var(--mute);margin:0 0 20px}
.editorial-filters{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 26px}
.editorial-filters a{display:inline-flex;align-items:center;min-height:40px;padding:5px 13px;border:1px solid #deceba;border-radius:var(--pill);background:#fffaf4;color:var(--ink);text-decoration:none;font-size:.94rem}
.editorial-filters a:hover{border-color:#9c5545}
.editorial-filters a[aria-current]{background:#735045;border-color:#735045;color:#fff;font-weight:700}
.editorial-recent{background:#fffaf4;border:1px solid #e6d9c8;border-radius:22px;padding:20px 24px}
.editorial-recent h2,.editorial-archive h2{font-size:1.45rem;margin:0 0 12px}
.editorial-recent-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px 26px}
.editorial-recent-list li{border-top:1px solid #eadfce;padding:13px 0 0}
.editorial-recent-list h3,.editorial-archive-list h4{font-size:1.06rem;line-height:1.3;margin:0}
.editorial-summary{color:var(--mute);font-size:.92rem;line-height:1.5;margin:6px 0 0}
.editorial-recent+.editorial-archive{margin-top:30px}
.editorial-month{display:grid;grid-template-columns:148px minmax(0,1fr);gap:8px 18px;border-top:1px solid #deceba;padding-top:12px;margin:0 0 20px}
.editorial-month h3{font-size:1rem;color:#704d3f;margin:0}
.editorial-archive-list li{padding:10px 0;border-bottom:1px solid #eadfce}
.editorial-archive-list li:first-child{padding-top:0}
.editorial-byline a{color:#8f493b;text-underline-offset:3px}
.editorial-byline{border-bottom:1px solid #e6d9c8;margin:0 0 18px;padding:0 0 12px}
.editorial-byline>a{display:inline-block;font-size:.94rem;font-weight:700;margin-bottom:4px}
.editorial-byline .editorial-meta{margin:0}
@media(max-width:680px){
  .editorial-recent-list,.editorial-month{grid-template-columns:minmax(0,1fr)}
  .editorial-recent{padding:14px 16px}
  .editorial-recent-list{row-gap:12px}
}
.public-main.art{max-width:760px;position:relative}
.editorial-pets{position:absolute;inset:0;pointer-events:none}
.editorial-pets::before,.editorial-pets::after{content:"";position:absolute;width:62px;height:62px;background:center/contain no-repeat}
.editorial-pets::before{top:0;right:18px;background-image:url(/images/stati/ginger.webp)}
.editorial-pets::after{bottom:0;left:18px;background-image:url(/images/stati/retriever.webp)}
.public-main.art:has(.editorial-pets){padding-top:64px;padding-bottom:72px}
@media(min-width:1000px){
  .public-main.art:has(.editorial-pets){padding-top:32px;padding-bottom:32px}
  .editorial-pets::before,.editorial-pets::after{position:sticky;display:block;width:94px;height:94px}
  .editorial-pets::before{float:left;top:31vh;margin-left:-100px}
  .editorial-pets::after{float:right;top:59vh;margin-right:-100px}
}
@media print{
  .editorial-pets{display:none}
  .public-main.art:has(.editorial-pets){padding-block:0}
}"""

def _archive_row(path: str, article: dict, *, fresh: bool = False) -> str:
    description = article.get("description", article["lead"]).split(". ", 1)[0].strip()
    if not description.endswith((".", "!", "?", "…")):
        description += "."
    teaser = f'<p class="editorial-summary">{_e(description)}</p>' if fresh else ""
    heading = "h3" if fresh else "h4"
    return (f'<li>{_article_meta(article, fresh=fresh)}'
            f'<{heading}><a href="{_e(path)}">{_e(article["h1"])}</a></{heading}>{teaser}</li>')


def render_index(base: str, topic: str = "", *, today: date | None = None) -> str:
    today = today or datetime.now(MOSCOW).date()
    title = "Статьи о питомцах: уход и поездки — Зооконсьерж"
    desc = ("Практические советы по уходу за кошками и собаками. Выгул, зооняня, передержка "
            "и поездки с питомцем в Москве и Московской области.")
    filters = []
    for key, name in [("", "Все статьи"), *((key, info[0]) for key, info in TOPICS.items())]:
        href = f"{BASE}?topic={key}" if key else BASE
        current = ' aria-current="true"' if key == topic else ""
        filters.append(f'<a href="{href}"{current}>{_e(name)}</a>')
    ordered = _article_order()
    if topic in TOPICS:
        services = TOPICS[topic][1]
        ordered = [(path, article) for path, article in ordered if article["service"] in services]

    fresh = []
    older = []
    for path, article in ordered:
        if _is_fresh(_published(article), today):
            fresh.append(_archive_row(path, article, fresh=True))
        else:
            older.append((path, article))
    fresh_section = ""
    if fresh:
        fresh_section = (f'<section class="editorial-recent" aria-labelledby="recent-title">'
                         f'<h2 id="recent-title">Свежие публикации</h2>'
                         f'<ul class="editorial-recent-list">{"".join(fresh)}</ul></section>')
    months = []
    for month, rows in groupby(older, key=lambda item: _published(item[1])[:7]):
        year, month_num = month.split("-")
        entries = "".join(_archive_row(path, a) for path, a in rows)
        months.append(f'<div class="editorial-month"><h3>{_MONTH_NAMES[int(month_num) - 1]} {year}</h3>'
                      f'<ul class="editorial-archive-list">{entries}</ul></div>')
    archive = ""
    if months:
        heading = "Ранее" if fresh else "Архив"
        archive = (f'<section class="editorial-archive" aria-labelledby="archive-title">'
                   f'<h2 id="archive-title">{heading}</h2>{"".join(months)}</section>')
    return _head(title, desc, f"{base}{BASE}", "", og_type="website", extra_css=ARTICLE_CSS) + f"""<body>{brand.public_header(wordmark=True)}<main class="public-main editorial-index">
<h1>Статьи о питомцах</h1>
<p class="editorial-intro">Практические советы по уходу, выгулу и поездкам с питомцами.</p>
<nav class="editorial-filters" aria-label="Рубрики статей">{"".join(filters)}</nav>
{fresh_section}
{archive}
</main>{brand.public_footer(wordmark=True)}</body></html>"""



def page(path, base, prices, topic):
    if path == BASE:
        if topic and topic not in TOPICS:
            raise web.HTTPFound(BASE)
        return render_index(base, topic)
    article = ARTICLES[path]
    published = _published(article)
    modified = article.get("updated", published)
    updated = f'<span>Обновлено {_time(modified)}</span>' if modified > published else ""
    author = article.get("author", EDITORIAL_AUTHOR)
    byline = (f'<div class="editorial-byline"><a href="/o-nas" rel="author">{_e(author)}</a>'
              f'<div class="editorial-meta"><span>Опубликовано {_time(published)}</span>{updated}</div></div>')
    return render_article(path, base, prices, byline=byline, author=author,
                          modified=modified, extra_css=ARTICLE_CSS, editorial=True)
