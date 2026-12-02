"""Check every internal link found on the crawled pages.

A link is BROKEN when it finally answers HTTP 4xx or 5xx (the brief's rule),
except 429 "Too Many Requests": that is the server rate-limiting *us*, not a
broken page, so it is reported as 'unverified' instead.
Timeouts / connection errors are not HTTP statuses either, so they are listed
as 'unreachable' rather than counted as broken.
"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import httpx

from . import config
from .crawler import CrawlResult, error_name
from .url_utils import dedup_key, is_internal


@dataclass
class LinkReport:
    checked: int = 0
    broken: list = field(default_factory=list)       # {url, status, found_on: [...]}
    unverified: list = field(default_factory=list)   # 429 / network errors
    not_checked: int = 0                             # over MAX_LINK_CHECKS
    skipped_by_robots: int = 0


def _check_one(client: httpx.Client, url: str):
    """Return (status or None, error). HEAD first (cheap); confirm any error with GET,
    because many servers answer HEAD with 403/404/405 while GET works."""
    try:
        resp = client.head(url)
        if resp.status_code < 400:
            return resp.status_code, None
        with client.stream("GET", url) as resp:
            return resp.status_code, None
    except httpx.TimeoutException:
        return None, "timeout"
    except httpx.HTTPError as exc:
        return None, error_name(exc)


def check_links(crawl: CrawlResult, client: httpx.Client,
                max_checks: int = config.MAX_LINK_CHECKS,
                workers: int = config.LINK_CHECK_WORKERS) -> LinkReport:
    # Links that differ only by ignored parameters (?source=SC&country=IN) are one target:
    # check one representative URL per target, but keep every page it was found on.
    ign = crawl.ignored_params
    sources, representative = defaultdict(set), {}
    for page in crawl.pages:
        for link in page.links:
            if is_internal(link.url, crawl.site_host):
                k = dedup_key(link.url, ign)
                sources[k].add(page.url)
                representative.setdefault(k, link.url)
    fetched = {dedup_key(u, ign): res for u, res in crawl.fetches.items()}

    report = LinkReport()
    statuses: dict = {}
    to_check = []
    for k in sorted(sources):
        url = representative[k]
        known = fetched.get(k)
        if known is not None:
            statuses[url] = (known.status, known.error)       # fetched during the crawl
        elif not crawl.robots.can_fetch(config.BOT_TOKEN, url):
            report.skipped_by_robots += 1
        else:
            to_check.append(url)

    report.not_checked = max(0, len(to_check) - max_checks)
    to_check = to_check[:max_checks]
    if to_check:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for url, outcome in zip(to_check, pool.map(lambda u: _check_one(client, u), to_check)):
                statuses[url] = outcome

    key_of = {representative[k]: k for k in representative}
    for url, (status, error) in sorted(statuses.items()):
        report.checked += 1
        found_on = sorted(sources[key_of[url]])
        if status is None:
            report.unverified.append({"url": url, "reason": error or "network_error", "found_on": found_on})
        elif status == 429:
            report.unverified.append({"url": url, "reason": "rate_limited (HTTP 429)", "found_on": found_on})
        elif status >= 400:
            report.broken.append({"url": url, "status": status, "found_on": found_on})
    return report
