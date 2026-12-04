"""Оформление рубрики. Загружается только при открытии /stati и материалов."""
from datetime import date, datetime
from itertools import groupby
from zoneinfo import ZoneInfo

from aiohttp import web

import brand
from articles import ARTICLES, BASE, PUBLISHED, _e, _head, _ru_date, render_article

EDITORIAL_AUTHOR = "Редакция «Зооконсьержа»"
MOSCOW = ZoneInfo("Europe/Moscow")
FRESH_DAYS = 7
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
    return next((name for name, services in TOPICS.values() if article["service"] in services), "Уход за питомцами")


def _article_meta(article: dict, today: date) -> str:
    published = _published(article)
    fresh = '<span class="editorial-fresh">Новое</span>' if _is_fresh(published, today) else ""
    return (f'<p class="editorial-meta"><span>{_e(_topic(article))}</span>{_time(published)}{fresh}</p>')


ARTICLE_CSS = """
.editorial-arrow{color:#8f493b;font-size:.95rem;font-weight:700;white-space:nowrap;text-underline-offset:3px}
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
.editorial-archive{margin-top:30px}
.editorial-month{display:grid;grid-template-columns:148px minmax(0,1fr);gap:8px 18px;border-top:1px solid #deceba;padding-top:12px;margin:0 0 20px}
.editorial-month h3{font-size:1rem;color:#704d3f;margin:0}
.editorial-archive-list li{padding:10px 0;border-bottom:1px solid #eadfce}
.editorial-archive-list li:first-child{padding-top:0}
.art .editorial-breadcrumb{color:var(--mute);font-size:.9rem}
.editorial-breadcrumb a,.editorial-byline a{color:#8f493b;text-underline-offset:3px}
.editorial-byline{border-bottom:1px solid #e6d9c8;margin:0 0 18px;padding:0 0 12px}
.editorial-byline>a{display:inline-block;font-size:.94rem;font-weight:700;margin-bottom:4px}
.editorial-byline .editorial-meta{margin:0}
@media(max-width:680px){
  .editorial-recent-list,.editorial-month{grid-template-columns:minmax(0,1fr)}
  .editorial-recent{padding:14px 16px}
  .editorial-recent-list{row-gap:12px}
}
.public-main.art{max-width:760px}"""

def _archive_row(path: str, article: dict, today: date, *, fresh: bool = False) -> str:
    description = article.get("description", article["lead"]).split(". ", 1)[0].strip()
    if not description.endswith((".", "!", "?", "…")):
        description += "."
    teaser = f'<p class="editorial-summary">{_e(description)}</p>' if fresh else ""
    heading = "h3" if fresh else "h4"
    return (f'<li>{_article_meta(article, today)}'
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
            fresh.append(_archive_row(path, article, today, fresh=True))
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
        entries = "".join(_archive_row(path, a, today) for path, a in rows)
        months.append(f'<div class="editorial-month"><h3>{_MONTH_NAMES[int(month_num) - 1]} {year}</h3>'
                      f'<ul class="editorial-archive-list">{entries}</ul></div>')
    archive = ""
    if months:
        heading = "Ранее" if fresh else "Архив"
        archive = (f'<section class="editorial-archive" aria-labelledby="archive-title">'
                   f'<h2 id="archive-title">{heading}</h2>{"".join(months)}</section>')
    return _head(title, desc, f"{base}{BASE}", "", og_type="website", extra_css=ARTICLE_CSS) + f"""<body>{brand.public_header()}<main class="public-main editorial-index">
<h1>Статьи о питомцах</h1>
<p class="editorial-intro">Практические советы по уходу, выгулу и поездкам с питомцами.</p>
<nav class="editorial-filters" aria-label="Рубрики статей">{"".join(filters)}</nav>
{fresh_section}
{archive}
</main>{brand.public_footer()}</body></html>"""



def page(path, base, prices, topic):
    if path == BASE:
        if topic and topic not in TOPICS:
            raise web.HTTPFound(BASE)
        return render_index(base, topic)
    article = ARTICLES[path]
    published = _published(article)
    modified = article.get("updated", published)
    updated = f'<span>Обновлено {_time(modified)}</span>' if modified > published else ""
    byline = (f'<div class="editorial-byline"><a href="/o-nas" rel="author">{_e(EDITORIAL_AUTHOR)}</a>'
              f'<div class="editorial-meta"><span>Опубликовано {_time(published)}</span>{updated}</div></div>')
    return render_article(path, base, prices, byline=byline, author=EDITORIAL_AUTHOR,
                          modified=modified, extra_css=ARTICLE_CSS)
