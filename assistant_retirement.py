"""Keep the cloud CRM and request desk available after retiring the legacy web assistant."""
import re

REQUEST_DESK_LINK = '<a class="btn small" href="/request-desk/">Работа с заявками</a>'.encode()
LEGACY_LINK = re.compile(rb'<a\b[^>]*\bhref="/w/\?from=crm"[^>]*>[^<]*</a>')


def request_desk_link(page: bytes) -> bytes:
    if b'href="/request-desk/"' in page:
        return page
    page, count = LEGACY_LINK.subn(REQUEST_DESK_LINK, page, count=1)
    if count:
        return page
    return page.replace(b'<a id="add-top"', REQUEST_DESK_LINK + b'\n<a id="add-top"', 1)


def disable_worker(contexts) -> None:
    for context in tuple(contexts):
        if context.__module__ == "assistant_proxy" and context.__name__ == "_service":
            contexts.remove(context)
