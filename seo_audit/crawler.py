"""Breadth-first crawler for one site.

Scope rules (see DECISIONS.md):
  * same site only: www.example.com and example.com count as one site, other
    subdomains (docs.example.com) do not;
  * respects robots.txt for our own bot token;
  * stops after `max_pages` fetches; BFS means the pages closest to the home
    page (the ones marketers care about most) are audited first;
  * does not execute JavaScript.
"""
import time
from collections import deque
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

from . import config
from .page_parser import PageData, parse_page
from .robots import RobotsTxt
from .url_utils import (dedup_key, is_internal, normalize_url, params_dropped_by_canonical,
                        site_key, strip_params)


class SiteUnreachableError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class FetchResult:
    url: str                 # URL we asked for
    final_url: str           # after redirects
    status: int | None       # None = network error
    content_type: str = ""
    error: str | None = None
    elapsed_ms: int = 0
    headers: dict = field(default_factory=dict)


@dataclass
class CrawlResult:
    start_url: str
    site_host: str
    robots: RobotsTxt
    pages: list = field(default_factory=list)          # list[PageData], HTML pages only
    fetches: dict = field(default_factory=dict)        # url -> FetchResult (every URL we fetched)
    skipped_by_robots: list = field(default_factory=list)
    non_html: list = field(default_factory=list)
    truncated: bool = False                            # True if more internal pages were queued than crawled
    queued_not_crawled: int = 0
    ignored_params: set = field(default_factory=set)   # site-specific params learned from canonicals


def make_client(transport=None) -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": config.USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"},
        timeout=config.REQUEST_TIMEOUT_SECONDS,
        follow_redirects=True,
        max_redirects=5,
        transport=transport,
    )


def _looks_like_page(url: str) -> bool:
    return not urlsplit(url).path.lower().endswith(config.NON_PAGE_EXTENSIONS)


def fetch(client: httpx.Client, url: str):
    """GET a URL. Returns (FetchResult, body text or None)."""
    started = time.monotonic()
    try:
        resp = client.get(url)
    except httpx.TooManyRedirects:
        return FetchResult(url, url, None, error="too_many_redirects"), None
    except httpx.TimeoutException:
        return FetchResult(url, url, None, error="timeout"), None
    except httpx.HTTPError as exc:
        return FetchResult(url, url, None, error=f"network_error: {type(exc).__name__}"), None
    elapsed = int((time.monotonic() - started) * 1000)
    ctype = resp.headers.get("content-type", "").lower()
    headers = {k.lower(): v for k, v in resp.headers.items()}
    result = FetchResult(url, normalize_url(str(resp.url)), resp.status_code, ctype, None, elapsed, headers)
    body = None
    if "html" in ctype and len(resp.content) <= config.MAX_HTML_BYTES:
        body = resp.text
    return result, body


def load_robots(client: httpx.Client, base: str) -> RobotsTxt:
    parts = urlsplit(base)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        resp = client.get(robots_url)
    except httpx.HTTPError:
        return RobotsTxt(status="error")
    if resp.status_code == 200 and "html" not in resp.headers.get("content-type", "").lower():
        return RobotsTxt(resp.text, status="ok")
    if 400 <= resp.status_code < 500 or resp.status_code == 200:
        # 4xx (or an HTML page served at /robots.txt) means "no rules": allow all.
        return RobotsTxt(status="missing")
    return RobotsTxt(status="error")


def crawl(start_url: str, client: httpx.Client, max_pages: int = config.DEFAULT_MAX_PAGES,
          delay: float | None = None) -> CrawlResult:
    delay = config.CRAWL_DELAY_SECONDS if delay is None else delay

    first, body = fetch(client, start_url)
    if first.status is None:
        raise SiteUnreachableError("site_unreachable", f"Could not reach {start_url} ({first.error}).")
    if first.status >= 400:
        raise SiteUnreachableError("start_page_error", f"{start_url} returned HTTP {first.status}.")
    if body is None:
        raise SiteUnreachableError("not_html", f"{start_url} did not return an HTML page ({first.content_type or 'unknown type'}).")

    home = first.final_url                         # e.g. http://x.com -> https://www.x.com/
    site_host = urlsplit(home).hostname or ""
    if site_key(site_host) != site_key(urlsplit(start_url).hostname or ""):
        # mail.google.com -> accounts.google.com sign-in: auditing that page would report on
        # the wrong site. Same-site redirects (http->https, apex->www) are fine.
        raise SiteUnreachableError(
            "redirected_off_site",
            f"{start_url} redirects to another site ({site_host}), often a login page. "
            "Enter the product's public website URL instead.")
    robots = load_robots(client, home)
    if not robots.can_fetch(config.BOT_TOKEN, home):
        raise SiteUnreachableError("blocked_by_robots", "The site's robots.txt does not allow crawling its home page.")

    result = CrawlResult(start_url=home, site_host=site_host, robots=robots)
    result.fetches[start_url] = first
    result.fetches[home] = first

    queue = deque()
    ignored = result.ignored_params                # grows as canonical tags teach us
    key = lambda u: dedup_key(u, ignored)          # noqa: E731
    queued = {key(start_url), key(home)}           # www./apex variants count once
    pending = [(home, first, body)]                # first page already fetched
    audited = set()                                # dedup keys of pages already parsed
    fetched_count = 1

    while pending or queue:
        if pending:
            url, res, html = pending.pop()
        else:
            if fetched_count >= max_pages:
                result.truncated = True
                result.queued_not_crawled = len(queue)
                break
            # Queued before we learned a parameter? Fetch the clean URL, once.
            url = strip_params(queue.popleft(), ignored)
            if url in result.fetches or key(url) in audited:
                continue
            if delay:
                time.sleep(delay)
            res, html = fetch(client, url)
            fetched_count += 1
            result.fetches[url] = res
            if res.final_url != url:
                # Redirected (e.g. /pricing -> /pricing/). Audit the target once only.
                if res.final_url in result.fetches:
                    continue
                queued.add(key(res.final_url))
                result.fetches[res.final_url] = res
                if not is_internal(res.final_url, site_host):
                    continue

        if res.status is None or res.status >= 400:
            continue
        if html is None:
            result.non_html.append(url)
            continue

        # Last line of defence against duplicates, whatever the route: a link, a redirect
        # (notebook.google.com/download -> /?utm_source=...), www vs apex.
        if key(res.final_url) in audited:
            continue
        audited.add(key(res.final_url))

        page: PageData = parse_page(res.final_url, res.status, html, res.headers)
        result.pages.append(page)
        if page.canonical:
            ignored |= params_dropped_by_canonical(page.url, page.canonical)

        for link in page.links:
            target = link.url
            if key(target) in queued or not is_internal(target, site_host) or not _looks_like_page(target):
                continue
            queued.add(key(target))
            target = strip_params(target, ignored)
            if not robots.can_fetch(config.BOT_TOKEN, target):
                result.skipped_by_robots.append(target)
                continue
            queue.append(target)

    # Pages audited before a parameter was learned may be variants of each other
    # (/sign-up/?source=SC and /sign-up/?ref=domain&source=SC): keep the first of each.
    unique, seen = [], set()
    for p in result.pages:
        if key(p.url) not in seen:
            seen.add(key(p.url))
            unique.append(p)
    result.pages = unique
    return result
