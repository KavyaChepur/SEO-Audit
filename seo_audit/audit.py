"""Orchestration: validate -> crawl -> check links -> metrics -> score -> actions.

A straight pipeline, deliberately not an agent loop: every number must be
reproducible from the crawl, and only the last step (wording the action list)
is allowed to be non-deterministic.
"""
import time
import uuid
from datetime import datetime, timezone

from . import config, metrics
from .crawler import crawl, make_client
from .link_checker import check_links
from .llm import generate_actions, llm_from_env
from .url_utils import assert_public_host, validate_input_url

_NO_LLM = object()


def run_audit(url: str, max_pages: int = config.DEFAULT_MAX_PAGES, *, client=None, llm=_NO_LLM,
              include_actions: bool = True, check_public_host: bool = True, delay: float | None = None) -> dict:
    """Run a full audit. Raises InvalidURLError or SiteUnreachableError on bad input/site."""
    started = time.monotonic()
    start_url = validate_input_url(url)
    if check_public_host:
        assert_public_host(start_url)

    own_client = client is None
    client = client or make_client()
    try:
        crawl_result = crawl(start_url, client, max_pages=max_pages, delay=delay)
        link_report = check_links(crawl_result, client)
    finally:
        if own_client:
            client.close()

    metric_list = metrics.compute_all(crawl_result, link_report)
    audit = {
        "audit_id": uuid.uuid4().hex[:12],
        "url": start_url,
        "site": crawl_result.start_url,
        "audited_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "crawl": {
            "pages_crawled": len(crawl_result.pages),
            "urls_fetched": len({f.url for f in crawl_result.fetches.values()}),
            "max_pages": max_pages,
            "truncated": crawl_result.truncated,
            "queued_not_crawled": crawl_result.queued_not_crawled,
            "skipped_by_robots": len(crawl_result.skipped_by_robots),
            "non_html_urls": len(crawl_result.non_html),
            "robots_txt": crawl_result.robots.status,
            "ignored_url_parameters": sorted(crawl_result.ignored_params),
            "pages": [p.url for p in crawl_result.pages],
        },
        "overall": metrics.overall_score(metric_list),
        "metrics": metric_list,
        "limitations": [
            "JavaScript is not executed: content and links added only by client-side JS are not seen.",
            f"At most {max_pages} pages are crawled (breadth-first from the home page).",
            "AI crawler access is read from robots.txt only; CDN/firewall bot blocking is not detected.",
        ],
    }
    if link_report.not_checked:
        audit["limitations"].append(
            f"Broken links: {link_report.not_checked} internal links were not checked (limit {config.MAX_LINK_CHECKS}); "
            "the result covers the links that were checked.")
    if crawl_result.ignored_params:
        audit["limitations"].append(
            "URL parameters ignored because the site's canonical tags say they do not change the page: "
            + ", ".join(sorted(crawl_result.ignored_params)) + ".")
    if include_actions:
        if llm is _NO_LLM:
            llm = llm_from_env()
        audit["actions"] = generate_actions(audit, llm=llm)
    audit["duration_seconds"] = round(time.monotonic() - started, 1)
    return audit
