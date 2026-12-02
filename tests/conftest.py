"""A fake website served through httpx.MockTransport: tests never touch the network."""
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from seo_audit.audit import run_audit  # noqa: E402
from seo_audit.crawler import make_client  # noqa: E402

BASE = "https://shop.example.com"

GOOD_TITLE = "Acme Analytics — product analytics for teams"          # 44 chars
GOOD_META = ("Acme Analytics shows which features your customers use, "
             "so product and marketing teams can grow faster.")     # 105 chars
JSONLD = '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization","name":"Acme"}</script>'


def html(title=GOOD_TITLE, meta=GOOD_META, body="", head_extra=JSONLD):
    t = f"<title>{title}</title>" if title is not None else ""
    m = f'<meta name="description" content="{meta}">' if meta is not None else ""
    return f"<!DOCTYPE html><html><head>{t}{m}{head_extra}</head><body>{body}</body></html>"


def page(body_html, status=200, headers=None):
    return {"status": status, "body": body_html, "headers": {"content-type": "text/html; charset=utf-8", **(headers or {})}}


class FakeSite:
    """routes: path -> dict(status, body, headers) | callable(request) -> httpx.Response"""

    def __init__(self, routes, robots=None):
        self.routes = dict(routes)
        self.robots = robots
        self.requests = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, str(request.url)))
        path = request.url.path + (f"?{request.url.query.decode()}" if request.url.query else "")
        if request.url.host not in ("shop.example.com", "www.shop.example.com"):
            return httpx.Response(200, text="external", headers={"content-type": "text/html"})
        if path == "/robots.txt":
            if self.robots is None:
                return httpx.Response(404, text="not found")
            return httpx.Response(200, text=self.robots, headers={"content-type": "text/plain"})
        route = self.routes.get(path)
        if route is None:
            return httpx.Response(404, text="<html><title>Not found</title></html>", headers={"content-type": "text/html"})
        if callable(route):
            return route(request)
        return httpx.Response(route["status"], text=route["body"], headers=route["headers"])

    def client(self):
        return make_client(transport=httpx.MockTransport(self.handler))


@pytest.fixture
def audit_site():
    """Run a full audit against a FakeSite with no LLM and no delay."""
    def _run(site: FakeSite, max_pages=25, llm=None, url=BASE):
        with site.client() as client:
            return run_audit(url, max_pages=max_pages, client=client, llm=llm, check_public_host=False, delay=0)
    return _run


def metric(audit, metric_id):
    return next(m for m in audit["metrics"] if m["id"] == metric_id)
