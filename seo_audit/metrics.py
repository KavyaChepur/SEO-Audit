"""The five metrics. Every number in the report is computed here, from crawl data only.

Each metric returns the same shape:
  id, name, mandatory, why_it_matters, how_measured, pass_rule,
  passed (bool), score (0-100), summary (one line),
  issues (problems that break the pass rule, short strings for the action list),
  notes  (informational: worth a look, never a failure),
  details (raw per-page / per-link data).
"""
from urllib.parse import urlsplit

from . import config
from .crawler import CrawlResult
from .link_checker import LinkReport
from .page_parser import is_noindex
from .url_utils import dedup_key

# AI assistants' *search / user-fetch* crawlers. Blocking these removes the site
# from AI answers, so they are scored.
AI_SEARCH_BOTS = {
    "Googlebot": "Google Search and Google AI Overviews",
    "Bingbot": "Bing search and Microsoft Copilot",
    "OAI-SearchBot": "ChatGPT search results",
    "ChatGPT-User": "ChatGPT fetching a page a user asked about",
    "PerplexityBot": "Perplexity answers",
    "Claude-SearchBot": "Claude search results",
}
# *Training* crawlers. Blocking them is a legitimate business choice that does not
# hide the site from AI search, so they are reported for information only.
AI_TRAINING_BOTS = ["GPTBot", "ClaudeBot", "Google-Extended", "CCBot", "Applebot-Extended"]

# Account-flow pages are noindexed on purpose by most product sites.
ACCOUNT_PATH_WORDS = ("login", "log-in", "signin", "sign-in", "logout", "register", "signup", "sign-up",
                      "password", "account", "cart", "checkout")

HOMEPAGE_TYPES = {"Organization", "Corporation", "WebSite", "Product", "SoftwareApplication",
                  "WebApplication", "Brand", "LocalBusiness"}


def _pct(part: int, whole: int) -> int:
    return round(100 * part / whole) if whole else 0


def _search_pages(crawl: CrawlResult) -> list:
    """Pages that can appear in search. Title/meta and structured data only matter there,
    so noindex pages (login, signup...) are not audited for them."""
    return [p for p in crawl.pages if not is_noindex(p)]


def _same_page(a: str, b: str, ignored=frozenset()) -> bool:
    """True if two URLs differ only by trailing slash, letter case, www, tracking parameters or
    parameters the site's canonicals ignore. A canonical between such variants is correct
    (plausible.io/docs -> /docs/, website.com/x/?source=SC -> /x/), not a note."""
    norm = lambda u: dedup_key(u, ignored).rstrip("/").lower()   # noqa: E731
    return norm(a) == norm(b)


def _is_account_page(url: str) -> bool:
    segments = urlsplit(url).path.lower().strip("/").split("/")
    return any(seg in ACCOUNT_PATH_WORDS for seg in segments)


def _examples(urls, limit=5) -> str:
    urls = list(urls)
    shown = ", ".join(urls[:limit])
    return shown + (f" (+{len(urls) - limit} more)" if len(urls) > limit else "")


# 1. Title and meta description (mandatory) -----------------------------------

def title_meta(crawl: CrawlResult) -> dict:
    rows, title_ok_count, meta_ok_count = [], 0, 0
    missing_title, missing_meta = [], []
    long_title, short_title, long_meta, short_meta = [], [], [], []
    titles_seen: dict = {}
    pages = _search_pages(crawl)
    for p in pages:
        t_len = len(p.title) if p.title else 0
        m_len = len(p.meta_description) if p.meta_description else 0
        t_ok = p.title is not None and config.TITLE_MIN <= t_len <= config.TITLE_MAX
        m_ok = p.meta_description is not None and config.META_MIN <= m_len <= config.META_MAX
        title_ok_count += t_ok
        meta_ok_count += m_ok
        if p.title is None:
            missing_title.append(p.url)
        elif t_len > config.TITLE_MAX:
            long_title.append(f"{p.url} ({t_len} chars)")
        elif t_len < config.TITLE_MIN:
            short_title.append(f"{p.url} ({t_len} chars)")
        if p.meta_description is None:
            missing_meta.append(p.url)
        elif m_len > config.META_MAX:
            long_meta.append(f"{p.url} ({m_len} chars)")
        elif m_len < config.META_MIN:
            short_meta.append(f"{p.url} ({m_len} chars)")
        if p.title:
            titles_seen.setdefault(p.title, []).append(p.url)
        rows.append({
            "url": p.url,
            "title": p.title, "title_present": p.title is not None, "title_length": t_len, "title_pass": t_ok,
            "meta_description": p.meta_description, "meta_present": p.meta_description is not None,
            "meta_length": m_len, "meta_pass": m_ok,
            "multiple_titles": p.title_count > 1, "multiple_meta_descriptions": p.meta_description_count > 1,
        })

    n = len(pages)
    excluded = len(crawl.pages) - n
    duplicates = {t: u for t, u in titles_seen.items() if len(u) > 1}
    issues, notes = [], []
    if missing_title:
        issues.append(f"{len(missing_title)} page(s) have no title: {_examples(missing_title)}")
    if long_title:
        issues.append(f"{len(long_title)} title(s) longer than {config.TITLE_MAX} chars: {_examples(long_title)}")
    if short_title:
        issues.append(f"{len(short_title)} title(s) shorter than {config.TITLE_MIN} chars: {_examples(short_title)}")
    if missing_meta:
        issues.append(f"{len(missing_meta)} page(s) have no meta description: {_examples(missing_meta)}")
    if long_meta:
        issues.append(f"{len(long_meta)} meta description(s) longer than {config.META_MAX} chars: {_examples(long_meta)}")
    if short_meta:
        issues.append(f"{len(short_meta)} meta description(s) shorter than {config.META_MIN} chars: {_examples(short_meta)}")
    if duplicates:
        notes.append(f"{len(duplicates)} title(s) are shared by several pages: "
                     + "; ".join(f"'{t}' on {_examples(u, 3)}" for t, u in list(duplicates.items())[:3]))

    both_ok = sum(1 for r in rows if r["title_pass"] and r["meta_pass"])
    return {
        "id": "title_meta",
        "name": "Title and meta description",
        "mandatory": True,
        "why_it_matters": "The title and meta description are what a searcher sees in the result before clicking. "
                          "Missing or truncated ones lower click-through rate even when the page ranks.",
        "how_measured": "For every crawled HTML page that is not noindex: first <title> in the document (SVG titles "
                        "ignored) and <meta name=\"description\">, whitespace collapsed, length in characters.",
        "pass_rule": f"Title {config.TITLE_MIN}-{config.TITLE_MAX} chars and meta description "
                     f"{config.META_MIN}-{config.META_MAX} chars on every page (bounds inclusive).",
        "passed": n > 0 and both_ok == n,
        "score": _pct(title_ok_count + meta_ok_count, 2 * n),
        "summary": f"{both_ok} of {n} pages pass both checks; titles OK on {title_ok_count}, "
                   f"meta descriptions OK on {meta_ok_count}."
                   + (f" {excluded} noindex page(s) not audited." if excluded else ""),
        "issues": issues,
        "notes": notes,
        "details": {"pages": rows, "duplicate_titles": duplicates},
    }


# 2. Broken internal links (mandatory) ----------------------------------------

def broken_links(report: LinkReport) -> dict:
    n_broken = len(report.broken)
    issues = [f"{b['url']} returns HTTP {b['status']}, linked from {_examples(b['found_on'], 3)}"
              for b in report.broken[:10]]
    if n_broken > 10:
        issues.append(f"...and {n_broken - 10} more broken links")
    notes = []
    if report.unverified:
        notes.append(f"{len(report.unverified)} link(s) could not be verified (timeout or rate limit): "
                     f"{_examples(u['url'] for u in report.unverified)}")
    return {
        "id": "broken_links",
        "name": "Broken internal links",
        "mandatory": True,
        "why_it_matters": "A broken link is a dead end for a visitor who was about to convert, and wastes the "
                          "search engine's crawl on pages that do not exist.",
        "how_measured": "Every same-site <a href> on the crawled pages is requested (HEAD, confirmed with GET on "
                        "an error). Final status after redirects is used. 429 and network errors are 'unverified'.",
        "pass_rule": "Zero internal links answering HTTP 4xx or 5xx.",
        "passed": n_broken == 0,
        "score": max(0, 100 - 10 * n_broken),
        "summary": f"{n_broken} broken of {report.checked} internal links checked"
                   + (f"; {len(report.unverified)} unverified" if report.unverified else "")
                   + (f"; {report.not_checked} not checked (limit)" if report.not_checked else ""),
        "issues": issues,
        "notes": notes,
        "details": {"checked": report.checked, "broken": report.broken, "unverified": report.unverified,
                    "not_checked_over_limit": report.not_checked,
                    "skipped_by_robots": report.skipped_by_robots},
    }


# 3. Indexability (choice) -----------------------------------------------------

def indexability(crawl: CrawlResult) -> dict:
    rows, blocked, canonicalised, intentional = [], [], [], []
    for p in crawl.pages:
        reasons = []
        if is_noindex(p):
            if _is_account_page(p.url):
                intentional.append(p.url)
                rows.append({"url": p.url, "indexable": False, "reasons": ["noindex (account page, intended)"],
                             "canonical": p.canonical, "canonical_points_elsewhere": False, "intentional": True})
                continue
            reasons.append("noindex")
        if not crawl.robots.can_fetch("Googlebot", p.url):
            reasons.append("blocked for Googlebot in robots.txt")
        canonical_elsewhere = p.canonical is not None and not _same_page(p.canonical, p.url, crawl.ignored_params)
        rows.append({"url": p.url, "indexable": not reasons, "reasons": reasons,
                     "canonical": p.canonical, "canonical_points_elsewhere": canonical_elsewhere,
                     "intentional": False})
        if reasons:
            blocked.append(f"{p.url} ({', '.join(reasons)})")
        elif canonical_elsewhere:
            canonicalised.append(f"{p.url} -> {p.canonical}")

    # Left out of the denominator: pages whose canonical points elsewhere (a deliberate
    # consolidation) and noindexed account pages (login, signup, cart...).
    considered = [r for r in rows if not r["intentional"] and (r["reasons"] or not r["canonical_points_elsewhere"])]
    indexable = sum(1 for r in considered if r["indexable"])
    home_row = next((r for r in rows if r["url"] == crawl.start_url), None)
    home_ok = bool(home_row and home_row["indexable"])
    # Nothing left to count (every page canonicalised/intentional) means nothing is wrongly hidden.
    pct = _pct(indexable, len(considered)) if considered else 100
    issues, notes = [], []
    if not home_ok:
        issues.append(f"The home page {crawl.start_url} cannot be indexed")
    if blocked:
        issues.append(f"{len(blocked)} page(s) are hidden from search: {_examples(blocked)}")
    if canonicalised:
        notes.append(f"{len(canonicalised)} page(s) declare a canonical URL other than themselves (check intended): "
                      f"{_examples(canonicalised)}")
    # A canonical URL should answer 200 itself. website.com: every page names /x/ as canonical,
    # but /x/ answers 302 -> /x/?source=SC&country=IN: conflicting signals for search engines.
    redirecting = []
    for p in crawl.pages:
        target = crawl.fetches.get(p.canonical) if p.canonical else None
        if target and target.status and target.status < 400 and target.final_url != p.canonical:
            entry = f"{p.canonical} -> {target.final_url}"
            if entry not in redirecting:
                redirecting.append(entry)
    if redirecting:
        notes.append(f"{len(redirecting)} canonical URL(s) redirect elsewhere instead of answering directly "
                     f"(may depend on visitor country): {_examples(redirecting)}")
    if crawl.robots.status == "error":
        issues.append("robots.txt returned a server error; Google may pause crawling the whole site")
    return {
        "id": "indexability",
        "name": "Indexability",
        "mandatory": False,
        "why_it_matters": "A page that search engines are told not to index cannot rank or be cited, however good it "
                          "is. A stray 'noindex' left over from staging is one of the most expensive SEO mistakes.",
        "how_measured": "Per crawled page: <meta name=robots|googlebot> and X-Robots-Tag header for noindex/none, "
                        "robots.txt rules for Googlebot (longest-match), and whether rel=canonical points elsewhere.",
        "pass_rule": "Home page indexable and at least 90% of audited pages indexable (account pages such as "
                     "login/signup/cart, and pages canonicalised elsewhere, are not counted).",
        "passed": home_ok and pct >= 90,
        "score": pct if home_ok else 0,
        "summary": f"{indexable} of {len(considered)} pages indexable"
                   + (f"; {len(canonicalised)} canonicalised to another URL" if canonicalised else "")
                   + (f"; {len(intentional)} account page(s) noindexed on purpose" if intentional else "")
                   + ("" if home_ok else "; HOME PAGE NOT INDEXABLE"),
        "issues": issues,
        "notes": notes,
        "details": {"pages": rows, "robots_txt_status": crawl.robots.status,
                    "redirecting_canonicals": redirecting},
    }


# 4. AI search crawler access (choice, AI-search signal) ------------------------

def ai_crawler_access(crawl: CrawlResult) -> dict:
    urls = [p.url for p in crawl.pages] or [crawl.start_url]
    bots, fractions, blocked_bots = [], [], []
    for bot, product in AI_SEARCH_BOTS.items():
        allowed = [u for u in urls if crawl.robots.can_fetch(bot, u)]
        frac = len(allowed) / len(urls)
        fractions.append(frac)
        home_allowed = crawl.robots.can_fetch(bot, crawl.start_url)
        state = "allowed" if frac == 1 else ("blocked" if not allowed else "partial")
        bots.append({"bot": bot, "used_by": product, "state": state, "home_allowed": home_allowed,
                     "pages_allowed": len(allowed), "pages_checked": len(urls),
                     "has_own_rules": crawl.robots.has_group_for(bot)})
        if state != "allowed":
            blocked_bots.append(f"{bot} ({state}; {product})")
    training = [{"bot": b, "allowed_home": crawl.robots.can_fetch(b, crawl.start_url)} for b in AI_TRAINING_BOTS]
    score = round(100 * sum(fractions) / len(fractions))
    all_home = all(b["home_allowed"] for b in bots)
    issues = [f"robots.txt blocks {b}" for b in blocked_bots]
    return {
        "id": "ai_crawler_access",
        "name": "AI search crawler access",
        "mandatory": False,
        "why_it_matters": "ChatGPT, Perplexity, Copilot, Claude and Google AI Overviews can only cite pages their "
                          "crawlers may read. A robots.txt copied from a 'block AI' template can silently remove the "
                          "product from AI answers, where buyers increasingly research.",
        "how_measured": "robots.txt is evaluated (Google's longest-match rules) for each AI search/user-fetch "
                        "crawler against every crawled page. Training-only crawlers are listed but not scored.",
        "pass_rule": "Every listed AI search crawler may fetch the home page, and the average share of pages allowed is at least 90%.",
        "passed": all_home and score >= 90,
        "score": score,
        "summary": f"{sum(1 for b in bots if b['state'] == 'allowed')} of {len(bots)} AI search crawlers fully allowed"
                   + (f"; robots.txt {crawl.robots.status}" if crawl.robots.status != "ok" else ""),
        "issues": issues,
        "notes": [],
        "details": {"search_bots": bots, "training_bots_info_only": training,
                    "robots_txt_status": crawl.robots.status, "sitemaps_declared": crawl.robots.sitemaps},
    }


# 5. Structured data (choice, AI-search signal) ---------------------------------

def structured_data(crawl: CrawlResult) -> dict:
    rows, without, invalid = [], [], []
    for p in _search_pages(crawl):
        ok = p.jsonld_valid > 0 and p.jsonld_invalid == 0
        rows.append({"url": p.url, "jsonld_blocks": p.jsonld_valid, "invalid_blocks": p.jsonld_invalid,
                     "types": sorted(set(p.jsonld_types)), "pass": ok})
        if p.jsonld_invalid:
            invalid.append(p.url)
        elif not p.jsonld_valid:
            without.append(p.url)
    n = len(rows)
    passing = sum(1 for r in rows if r["pass"])
    home = next((p for p in crawl.pages if p.url == crawl.start_url), None)
    home_types = sorted(set(home.jsonld_types) & HOMEPAGE_TYPES) if home else []
    pct = _pct(passing, n)
    issues = []
    if not home_types:
        issues.append("The home page has no Organization/WebSite/Product/SoftwareApplication JSON-LD")
    if invalid:
        issues.append(f"{len(invalid)} page(s) have JSON-LD that does not parse: {_examples(invalid)}")
    if without:
        issues.append(f"{len(without)} page(s) have no JSON-LD structured data: {_examples(without)}")
    return {
        "id": "structured_data",
        "name": "Structured data (JSON-LD)",
        "mandatory": False,
        "why_it_matters": "Schema.org markup tells search engines and AI systems, unambiguously, what the product "
                          "is, who makes it and what it costs. It enables rich results and helps AI answers quote "
                          "the brand correctly.",
        "how_measured": "Per crawled page that is not noindex: <script type=\"application/ld+json\"> blocks are JSON-parsed and their "
                        "@type values collected (including @graph). Microdata/RDFa are not counted.",
        "pass_rule": "Home page declares Organization, WebSite, Product or SoftwareApplication, and at least 80% "
                     "of pages carry valid JSON-LD with no unparseable blocks.",
        "passed": bool(home_types) and pct >= 80,
        "score": pct,
        "summary": f"{passing} of {n} pages have valid JSON-LD; home page types: {', '.join(home_types) or 'none'}",
        "issues": issues,
        "notes": [],
        "details": {"pages": rows, "home_page_types": home_types},
    }


def compute_all(crawl: CrawlResult, links: LinkReport) -> list:
    return [title_meta(crawl), broken_links(links), indexability(crawl),
            ai_crawler_access(crawl), structured_data(crawl)]


def overall_score(metrics: list) -> dict:
    """Weighted average of metric scores (weights in config.SCORE_WEIGHTS)."""
    total_weight = sum(config.SCORE_WEIGHTS[m["id"]] for m in metrics)
    score = round(sum(m["score"] * config.SCORE_WEIGHTS[m["id"]] for m in metrics) / total_weight)
    grade = "A" if score >= 90 else "B" if score >= 75 else "C" if score >= 60 else "D" if score >= 40 else "F"
    return {
        "score": score,
        "grade": grade,
        "metrics_passed": sum(1 for m in metrics if m["passed"]),
        "breakdown": [{"metric": m["id"], "score": m["score"], "weight": config.SCORE_WEIGHTS[m["id"]]}
                      for m in metrics],
        "formula": "sum(metric_score * weight) / sum(weights); weights: "
                   + ", ".join(f"{k}={v}" for k, v in config.SCORE_WEIGHTS.items()),
    }
