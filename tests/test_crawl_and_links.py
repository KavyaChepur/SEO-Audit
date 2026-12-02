import httpx
import pytest

from conftest import BASE, JSONLD, FakeSite, html, metric, page
from seo_audit.crawler import SiteUnreachableError


def small_site():
    home_links = """
      <a href="/about">About</a> <a href="/about#team">Team</a>
      <a href="/pricing">Pricing</a> <a href="/missing">Old link</a>
      <a href="/old-features">Features</a> <a href="/brochure.pdf">PDF</a>
      <a href="https://other.example.org/x">External</a> <a href="mailto:hi@shop.example.com">Mail</a>
      <a href="https://www.shop.example.com/pricing">www variant</a>
    """
    return FakeSite({
        "/": page(html(body=home_links)),
        "/about": page(html(body='<a href="/">Home</a> <a href="/broken-server">Status</a>')),
        "/pricing": page(html()),
        "/old-features": {"status": 301, "body": "", "headers": {"location": f"{BASE}/about"}},
        "/brochure.pdf": {"status": 200, "body": "%PDF", "headers": {"content-type": "application/pdf"}},
        "/broken-server": page("<h1>error</h1>", status=500),
    })


def test_full_audit_of_valid_site(audit_site):
    site = small_site()
    audit = audit_site(site)

    # Structure of the response
    assert {"overall", "metrics", "crawl", "actions"} <= audit.keys()
    assert [m["id"] for m in audit["metrics"]] == [
        "title_meta", "broken_links", "indexability", "ai_crawler_access", "structured_data"]
    assert 0 <= audit["overall"]["score"] <= 100

    # Crawl: fragments deduplicated, redirect not double-counted, PDF not parsed, external never fetched
    crawled = audit["crawl"]["pages"]
    assert sorted(crawled) == [f"{BASE}/", f"{BASE}/about", f"{BASE}/pricing"]
    assert not any("other.example.org" in url for _, url in site.requests)

    # Broken links: 404 and 500 found, each with the page it was found on; 301->200 and the PDF are fine
    broken = {b["url"]: b for b in metric(audit, "broken_links")["details"]["broken"]}
    assert broken[f"{BASE}/missing"]["status"] == 404
    assert broken[f"{BASE}/missing"]["found_on"] == [f"{BASE}/"]
    assert broken[f"{BASE}/broken-server"]["status"] == 500
    assert broken[f"{BASE}/broken-server"]["found_on"] == [f"{BASE}/about"]
    assert len(broken) == 2
    assert metric(audit, "broken_links")["score"] == 80

    # Score really is the weighted average of the metric scores
    o = audit["overall"]
    expected = round(sum(b["score"] * b["weight"] for b in o["breakdown"]) / sum(b["weight"] for b in o["breakdown"]))
    assert o["score"] == expected


def test_rate_limited_link_is_unverified_not_broken(audit_site):
    site = FakeSite({
        "/": page(html(body='<a href="/busy">x</a> <a href="/head-not-allowed">y</a>')),
        "/busy": {"status": 429, "body": "", "headers": {"content-type": "text/html"}},
        # Server refuses HEAD with 405 but serves GET: must not be reported broken.
        "/head-not-allowed": lambda req: httpx.Response(405 if req.method == "HEAD" else 200,
                                                        text="ok", headers={"content-type": "text/html"}),
    })
    m = metric(audit_site(site, max_pages=1), "broken_links")
    assert m["details"]["broken"] == []
    assert [u["url"] for u in m["details"]["unverified"]] == [f"{BASE}/busy"]
    assert m["passed"]


def test_max_pages_limit_and_robots_disallow(audit_site):
    links = " ".join(f'<a href="/p{i}">p{i}</a>' for i in range(10)) + ' <a href="/private/x">secret</a>'
    routes = {"/": page(html(body=links)), "/private/x": page(html())}
    routes.update({f"/p{i}": page(html()) for i in range(10)})
    site = FakeSite(routes, robots="User-agent: *\nDisallow: /private\n")
    audit = audit_site(site, max_pages=4)
    assert audit["crawl"]["pages_crawled"] == 4
    assert audit["crawl"]["truncated"] is True
    assert audit["crawl"]["skipped_by_robots"] == 1
    assert ("GET", f"{BASE}/private/x") not in site.requests
    assert ("HEAD", f"{BASE}/private/x") not in site.requests


@pytest.mark.parametrize("routes, code", [
    ({"/": page("gone", status=404)}, "start_page_error"),
    ({"/": {"status": 200, "body": "{}", "headers": {"content-type": "application/json"}}}, "not_html"),
    ({"/": {"status": 302, "body": "", "headers": {"location": f"{BASE}/"}}}, "site_unreachable"),  # redirect loop
    # Real case: mail.google.com redirects to the accounts.google.com sign-in page.
    ({"/": {"status": 302, "body": "", "headers": {"location": "https://accounts.other.org/signin"}}},
     "redirected_off_site"),
])
def test_unusable_start_page_raises(audit_site, routes, code):
    with pytest.raises(SiteUnreachableError) as err:
        audit_site(FakeSite(routes))
    assert err.value.code == code


def test_network_failure_raises_site_unreachable(audit_site):
    class Down(FakeSite):
        def handler(self, request):
            raise httpx.ConnectError("connection refused", request=request)
    with pytest.raises(SiteUnreachableError) as err:
        audit_site(Down({}))
    assert err.value.code == "site_unreachable"


def test_tracking_parameter_url_is_not_crawled_as_a_second_page(audit_site):
    # Real case (notebook.google.com): the home page links to itself with ?utm_source=...,
    # which was audited as a 2nd page, doubling the title issue and creating a "shared title".
    site = FakeSite({"/": page(html(body='<a href="/?utm_source=web&utm_medium=x">Get the app</a>'
                                         '<a href="/pricing?gclid=abc">Pricing</a>')),
                     "/pricing": page(html(title="Pricing plans for teams of every size"))})
    audit = audit_site(site)
    # Tracking parameters are stripped before fetching: the clean /pricing is audited, once.
    assert sorted(audit["crawl"]["pages"]) == [f"{BASE}/", f"{BASE}/pricing"]
    assert not metric(audit, "title_meta")["notes"]


def test_redirect_to_tracking_url_of_home_page_is_not_a_second_page(audit_site):
    # Real case: notebook.google.com/download redirects to /?utm_source=...&utm_campaign=download_action
    site = FakeSite({"/": page(html(body='<a href="/download">Download</a>')),
                     "/download": {"status": 302, "body": "", "headers": {"location": f"{BASE}/?utm_source=nlm_web"}},
                     "/?utm_source=nlm_web": page(html())})
    audit = audit_site(site)
    assert audit["crawl"]["pages"] == [f"{BASE}/"]


def test_same_site_redirect_to_www_is_still_audited(audit_site):
    site = FakeSite({"/": {"status": 301, "body": "", "headers": {"location": "https://www.shop.example.com/home"}},
                     "/home": page(html())})
    assert audit_site(site)["site"] == "https://www.shop.example.com/home"


def test_site_specific_parameters_are_learned_from_canonical_tags(audit_site):
    # Real case (website.com): every internal link carries ?source=SC&country=IN and every
    # such page declares the clean URL as canonical. Before the fix, only parameter copies
    # were audited, indexability said "0 of 0 pages", and the LLM advised self-canonicals.
    def variant_page(path, title):
        return page(html(title=title, head_extra=JSONLD + f'<link rel="canonical" href="{BASE}{path}">',
                         body='<a href="/a/?source=SC&country=IN">a</a> <a href="/b/?source=SC&country=IN">b</a>'
                              ' <a href="/b/?ref=x&source=SC&country=IN">b again</a>'))
    site = FakeSite({
        "/": variant_page("/", "Home of the Acme website builder product"),
        "/a/?source=SC&country=IN": variant_page("/a/", "Page A about building websites quickly"),
        "/a/": variant_page("/a/", "Page A about building websites quickly"),
        "/b/": variant_page("/b/", "Page B about domains and email addresses"),
        "/b/?source=SC&country=IN": variant_page("/b/", "Page B about domains and email addresses"),
        "/b/?ref=x&source=SC&country=IN": variant_page("/b/", "Page B about domains and email addresses"),
    })
    audit = audit_site(site)
    assert audit["crawl"]["ignored_url_parameters"] == ["country", "source"]
    assert len(audit["crawl"]["pages"]) == 3                       # home, a, b: each once
    idx = metric(audit, "indexability")
    assert idx["notes"] == [] and "3 of 3 pages indexable" in idx["summary"]
    assert metric(audit, "title_meta")["notes"] == []               # no false "shared title"
