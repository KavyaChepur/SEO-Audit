"""Extract the SEO-relevant facts from one HTML page. Pure function: no network."""
import json
from dataclasses import dataclass, field

from bs4 import BeautifulSoup

from .url_utils import resolve_link


def clean_text(text) -> str:
    """Collapse whitespace the way a browser tab / search result shows it."""
    return " ".join((text or "").split())


@dataclass
class Link:
    url: str
    nofollow: bool = False


@dataclass
class PageData:
    url: str
    status: int
    title: str | None = None
    title_count: int = 0
    meta_description: str | None = None
    meta_description_count: int = 0
    meta_robots: str = ""            # merged content of <meta name=robots|googlebot>
    x_robots_tag: str = ""           # HTTP header
    canonical: str | None = None
    links: list = field(default_factory=list)            # list[Link]
    jsonld_types: list = field(default_factory=list)     # schema.org @type values
    jsonld_valid: int = 0
    jsonld_invalid: int = 0
    h1_count: int = 0


def _document_titles(soup):
    """<title> elements that belong to the document, not to inline <svg> icons.

    soup.title would happily return an SVG's <title> ("Close icon") when the
    page has no real title, which would wrongly report the page as titled.
    """
    return [t for t in soup.find_all("title") if t.find_parent("svg") is None]


def _collect_types(node, out: list) -> None:
    if isinstance(node, list):
        for item in node:
            _collect_types(item, out)
    elif isinstance(node, dict):
        t = node.get("@type")
        if isinstance(t, str):
            out.append(t)
        elif isinstance(t, list):
            out.extend(x for x in t if isinstance(x, str))
        if "@graph" in node:
            _collect_types(node["@graph"], out)


def parse_page(url: str, status: int, html: str, headers=None) -> PageData:
    headers = headers or {}
    soup = BeautifulSoup(html, "html.parser")
    page = PageData(url=url, status=status)

    titles = _document_titles(soup)
    page.title_count = len(titles)
    if titles:
        text = clean_text(titles[0].get_text())
        page.title = text or None

    descriptions = [
        m for m in soup.find_all("meta")
        if (m.get("name") or "").strip().lower() == "description"
    ]
    page.meta_description_count = len(descriptions)
    if descriptions:
        content = clean_text(descriptions[0].get("content"))
        page.meta_description = content or None

    robots_values = [
        (m.get("content") or "").lower()
        for m in soup.find_all("meta")
        if (m.get("name") or "").strip().lower() in ("robots", "googlebot")
    ]
    page.meta_robots = ",".join(robots_values)
    page.x_robots_tag = (headers.get("x-robots-tag") or "").lower()

    for link_tag in soup.find_all("link", href=True):
        rel = [r.lower() for r in (link_tag.get("rel") or [])]
        if "canonical" in rel:
            page.canonical = resolve_link(url, link_tag["href"])
            break

    seen = set()
    for a in soup.find_all("a", href=True):
        target = resolve_link(url, a["href"])
        if target and target not in seen:
            seen.add(target)
            rel = [r.lower() for r in (a.get("rel") or [])]
            page.links.append(Link(url=target, nofollow="nofollow" in rel))

    for script in soup.find_all("script", type=lambda t: t and t.strip().lower() == "application/ld+json"):
        raw = script.string or script.get_text() or ""
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            page.jsonld_invalid += 1
            continue
        page.jsonld_valid += 1
        _collect_types(data, page.jsonld_types)

    page.h1_count = len(soup.find_all("h1"))
    return page


def is_noindex(page: PageData) -> bool:
    """'noindex' or its shorthand 'none', in a robots meta tag or the X-Robots-Tag header."""
    directives = {d.strip() for d in (page.meta_robots + "," + page.x_robots_tag).split(",")}
    return "noindex" in directives or "none" in directives
