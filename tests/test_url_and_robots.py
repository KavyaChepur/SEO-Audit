import socket

import pytest

from seo_audit.robots import RobotsTxt
from seo_audit.url_utils import InvalidURLError, assert_public_host, resolve_link, validate_input_url


# --- valid inputs --------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("example.com", "https://example.com/"),                       # scheme added
    ("  HTTPS://Example.COM/Pricing#plans ", "https://example.com/Pricing"),  # trimmed, host lowered, fragment dropped
    ("http://example.com:80/a?b=1", "http://example.com/a?b=1"),   # default port removed, query kept
    ("example.com:8443/x", "https://example.com:8443/x"),
])
def test_valid_urls_are_normalised(raw, expected):
    assert validate_input_url(raw) == expected


# --- invalid inputs ------------------------------------------------------------

@pytest.mark.parametrize("raw, code", [
    ("", "empty_url"),
    (None, "empty_url"),
    ("ftp://example.com", "unsupported_scheme"),
    ("javascript:alert(1)", "unsupported_scheme"),
    ("mailto:someone@example.com", "unsupported_scheme"),
    ("http://user:secret@example.com", "credentials_in_url"),
    ("http://example.com:abc", "invalid_url"),
    ("http://intranet", "invalid_host"),
    ("http://exa mple.com", "invalid_url"),
])
def test_invalid_urls_are_rejected_with_a_code(raw, code):
    with pytest.raises(InvalidURLError) as err:
        validate_input_url(raw)
    assert err.value.code == code


def test_private_network_targets_are_blocked():
    def resolver(ip):
        return lambda host, port: [(socket.AF_INET, 0, 0, "", (ip, 0))]
    for url in ("http://localhost/", "http://127.0.0.1/", "http://169.254.169.254/latest/meta-data"):
        with pytest.raises(InvalidURLError) as err:
            assert_public_host(url)
        assert err.value.code == "blocked_host"
    with pytest.raises(InvalidURLError):  # public-looking name that resolves to a private IP
        assert_public_host("https://internal.example.com/", resolver=resolver("10.0.0.5"))
    assert_public_host("https://example.com/", resolver=resolver("93.184.215.14")) is None


def test_unresolvable_host_gives_host_not_found():
    def failing(host, port):
        raise socket.gaierror("nope")
    with pytest.raises(InvalidURLError) as err:
        assert_public_host("https://no-such-domain.example/", resolver=failing)
    assert err.value.code == "host_not_found"


def test_resolve_link_skips_non_web_links_and_drops_fragments():
    base = "https://example.com/blog/post"
    assert resolve_link(base, "../pricing#plans") == "https://example.com/pricing"
    assert resolve_link(base, "#top") is None
    assert resolve_link(base, "mailto:a@b.c") is None
    assert resolve_link(base, "tel:+123") is None
    assert resolve_link(base, "//cdn.example.com/x.js") == "https://cdn.example.com/x.js"


# --- robots.txt (Google semantics) --------------------------------------------

def test_robots_longest_match_wins_not_first_match():
    # urllib.robotparser would apply 'Disallow: /' first and block /blog too.
    r = RobotsTxt("User-agent: *\nDisallow: /\nAllow: /blog\n", status="ok")
    assert r.can_fetch("AnyBot", "https://x.com/blog/post")
    assert not r.can_fetch("AnyBot", "https://x.com/pricing")


def test_robots_wildcards_and_end_anchor():
    r = RobotsTxt("User-agent: *\nDisallow: /*.pdf$\nDisallow: /*?session=\n", status="ok")
    assert not r.can_fetch("x", "https://x.com/docs/guide.pdf")
    assert r.can_fetch("x", "https://x.com/docs/guide.pdf?v=2")
    assert not r.can_fetch("x", "https://x.com/app?session=abc")
    assert r.can_fetch("x", "https://x.com/app")


def test_robots_specific_group_overrides_wildcard_and_groups_share_rules():
    text = """
User-agent: GPTBot
User-agent: CCBot
Disallow: /

User-agent: *
Disallow: /admin
Sitemap: https://x.com/sitemap.xml
"""
    r = RobotsTxt(text, status="ok")
    assert not r.can_fetch("GPTBot", "https://x.com/")
    assert not r.can_fetch("ccbot", "https://x.com/")          # case-insensitive
    assert r.can_fetch("OAI-SearchBot", "https://x.com/")       # falls back to *
    assert not r.can_fetch("OAI-SearchBot", "https://x.com/admin/users")
    assert r.sitemaps == ["https://x.com/sitemap.xml"]


def test_missing_robots_allows_everything():
    assert RobotsTxt(status="missing").can_fetch("Googlebot", "https://x.com/anything")
