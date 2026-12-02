import pytest

from conftest import BASE, JSONLD, FakeSite, html, metric, page
from seo_audit.page_parser import is_noindex, parse_page


def test_title_ignores_svg_title_edge_case():
    # Page has no real <title>, only an icon's <svg><title>. soup.title would return "Close".
    doc = "<html><head></head><body><svg><title>Close</title></svg></body></html>"
    p = parse_page("https://x.com/", 200, doc)
    assert p.title is None and p.title_count == 0


def test_title_whitespace_and_entities_are_normalised():
    p = parse_page("https://x.com/", 200, "<title>\n  Fast &amp; simple\n   CRM  </title>")
    assert p.title == "Fast & simple CRM"
    assert len(p.title) == 17


def test_empty_meta_description_counts_as_missing():
    p = parse_page("https://x.com/", 200, '<meta name="Description" content="   ">')
    assert p.meta_description is None and p.meta_description_count == 1


def test_jsonld_graph_types_and_invalid_blocks():
    doc = """<script type="application/ld+json">{"@graph":[{"@type":"Organization"},{"@type":["WebSite","Thing"]}]}</script>
             <script type="application/ld+json">{"@type": "Product",}</script>"""
    p = parse_page("https://x.com/", 200, doc)
    assert p.jsonld_valid == 1 and p.jsonld_invalid == 1
    assert set(p.jsonld_types) == {"Organization", "WebSite", "Thing"}


def test_noindex_detection_meta_header_and_none():
    assert is_noindex(parse_page("u", 200, '<meta name="robots" content="NoIndex, follow">'))
    assert is_noindex(parse_page("u", 200, '<meta name="robots" content="none">'))
    assert is_noindex(parse_page("u", 200, "<p>x</p>", {"x-robots-tag": "noindex"}))
    assert not is_noindex(parse_page("u", 200, '<meta name="robots" content="index, follow">'))


@pytest.mark.parametrize("title_len, meta_len, title_pass, meta_pass", [
    (30, 70, True, True),      # lower bounds are inclusive
    (60, 160, True, True),     # upper bounds are inclusive
    (29, 69, False, False),
    (61, 161, False, False),
])
def test_title_and_meta_length_boundaries(audit_site, title_len, meta_len, title_pass, meta_pass):
    site = FakeSite({"/": page(html(title="T" * title_len, meta="M" * meta_len))})
    row = metric(audit_site(site), "title_meta")["details"]["pages"][0]
    assert (row["title_length"], row["meta_length"]) == (title_len, meta_len)
    assert (row["title_pass"], row["meta_pass"]) == (title_pass, meta_pass)


def test_missing_title_and_meta_fail_and_score_drops(audit_site):
    site = FakeSite({"/": page(html(body='<a href="/a">a</a>')), "/a": page(html(title=None, meta=None))})
    m = metric(audit_site(site), "title_meta")
    assert not m["passed"]
    assert m["score"] == 50                     # 2 of 4 checks pass
    assert any("no title" in i for i in m["issues"])


def test_noindex_home_page_zeroes_indexability(audit_site):
    head = '<meta name="robots" content="noindex">'
    site = FakeSite({"/": page(html(head_extra=head))})
    m = metric(audit_site(site), "indexability")
    assert not m["passed"] and m["score"] == 0


def test_ai_search_bots_blocked_but_training_bots_not_scored(audit_site):
    robots = "User-agent: GPTBot\nDisallow: /\n\nUser-agent: PerplexityBot\nDisallow: /\n"
    site = FakeSite({"/": page(html())}, robots=robots)
    m = metric(audit_site(site), "ai_crawler_access")
    states = {b["bot"]: b["state"] for b in m["details"]["search_bots"]}
    assert states["PerplexityBot"] == "blocked"
    assert states["OAI-SearchBot"] == "allowed"
    assert "GPTBot" not in states                       # training bot: info only
    assert not m["passed"] and m["score"] == round(100 * 5 / 6)


def test_structured_data_requires_homepage_entity(audit_site):
    site = FakeSite({"/": page(html(head_extra=""))})
    m = metric(audit_site(site), "structured_data")
    assert not m["passed"] and m["score"] == 0


def test_noindexed_account_pages_are_intended_and_not_audited_for_titles(audit_site):
    noindex = '<meta name="robots" content="noindex">'
    site = FakeSite({
        "/": page(html(body='<a href="/login">Log in</a> <a href="/features">Features</a>')),
        "/login": page(html(title="Log in", meta=None, head_extra=noindex)),        # bad title, but noindex
        "/features": page(html(head_extra=noindex + JSONLD)),                       # marketing page hidden: a real problem
    })
    audit = audit_site(site)
    tm = metric(audit, "title_meta")
    assert [r["url"] for r in tm["details"]["pages"]] == [f"{BASE}/"]               # noindex pages skipped
    idx = metric(audit, "indexability")
    rows = {r["url"]: r for r in idx["details"]["pages"]}
    assert rows[f"{BASE}/login"]["intentional"] is True
    assert rows[f"{BASE}/features"]["reasons"] == ["noindex"]
    assert idx["score"] == 50 and not idx["passed"]                                 # 1 of 2 counted pages


def test_canonical_to_url_variant_is_correct_not_a_note(audit_site):
    # Real case: plausible.io/docs declares /docs/ as canonical. Groq then advised "point it to
    # itself", which is wrong. Variants (slash, case, tracking params) are now recognised in code.
    site = FakeSite({
        "/": page(html(body='<a href="/docs">Docs</a> <a href="/old">Old</a>')),
        "/docs": page(html(head_extra=JSONLD + '<link rel="canonical" href="/docs/">')),
        "/old": page(html(head_extra=JSONLD + '<link rel="canonical" href="/new-page">')),
    })
    idx = metric(audit_site(site), "indexability")
    rows = {r["url"]: r for r in idx["details"]["pages"]}
    assert rows[f"{BASE}/docs"]["canonical_points_elsewhere"] is False
    assert idx["notes"] == [f"1 page(s) declare a canonical URL other than themselves (check intended): "
                            f"{BASE}/old -> {BASE}/new-page"]


def test_canonical_that_redirects_is_reported_as_a_note(audit_site):
    # Real case (website.com): /x/ declares canonical /x/, but /x/ answers 302 -> /x/?source=SC.
    site = FakeSite({
        "/": {"status": 302, "body": "", "headers": {"location": f"{BASE}/?source=SC"}},
        "/?source=SC": page(html(head_extra=JSONLD + f'<link rel="canonical" href="{BASE}/">')),
    })
    idx = metric(audit_site(site), "indexability")
    assert idx["passed"]
    assert idx["details"]["redirecting_canonicals"] == [f"{BASE}/ -> {BASE}/?source=SC"]
    assert "redirect elsewhere" in idx["notes"][0]
