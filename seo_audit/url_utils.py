"""URL validation and normalisation.

Two jobs:
1. Turn whatever a marketer types ("example.com", " https://Example.com/#top ")
   into one canonical form, so the crawler never visits the same page twice.
2. Refuse URLs the server should never fetch (non-HTTP schemes, credentials,
   localhost / private networks -> server-side request forgery).
"""
import ipaddress
import socket
from urllib.parse import parse_qsl, urljoin, urlsplit, urlunsplit


class InvalidURLError(ValueError):
    """The URL itself is unusable. `code` is a stable machine-readable string."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def normalize_url(url: str) -> str:
    """Canonical form: lower-case scheme/host, no fragment, no default port, path at least '/'."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    netloc = host
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"
    path = parts.path or "/"
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def validate_input_url(raw) -> str:
    """Validate a user-supplied URL and return it normalised. Raises InvalidURLError."""
    if not isinstance(raw, str) or not raw.strip():
        raise InvalidURLError("empty_url", "Provide a website URL, e.g. https://example.com")
    raw = raw.strip()
    if len(raw) > 2048:
        raise InvalidURLError("url_too_long", "URL is longer than 2048 characters.")
    if any(ch.isspace() for ch in raw):
        raise InvalidURLError("invalid_url", "URL must not contain spaces.")
    if "://" not in raw:
        # Marketers type "example.com"; assume https. Other schemes must be explicit.
        if ":" in raw.split("/")[0] and not raw.split("/")[0].rsplit(":", 1)[1].isdigit():
            raise InvalidURLError("unsupported_scheme", "Only http and https URLs can be audited.")
        raw = "https://" + raw
    parts = urlsplit(raw)
    if parts.scheme.lower() not in ("http", "https"):
        raise InvalidURLError("unsupported_scheme", "Only http and https URLs can be audited.")
    if parts.username or parts.password:
        raise InvalidURLError("credentials_in_url", "URLs with a username or password are not accepted.")
    try:
        port = parts.port  # raises ValueError on garbage like ':abc'
    except ValueError:
        raise InvalidURLError("invalid_url", "URL has an invalid port.") from None
    host = parts.hostname
    if not host:
        raise InvalidURLError("invalid_url", "URL has no host name.")
    if port is not None and port == 0:
        raise InvalidURLError("invalid_url", "URL has an invalid port.")
    if not _is_ip(host) and "." not in host and host != "localhost":
        raise InvalidURLError("invalid_host", f"'{host}' is not a public domain name.")
    return normalize_url(raw)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _is_private(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved
            or addr.is_multicast or addr.is_unspecified)


def public_ips(host: str, resolver=socket.getaddrinfo) -> list:
    """The addresses `host` resolves to, if every one of them is public.

    Raises InvalidURLError('host_not_found') if DNS fails and
    InvalidURLError('blocked_host') if any resolved address is private.
    """
    host = (host or "").lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        raise InvalidURLError("blocked_host", "Local addresses cannot be audited.")
    if _is_ip(host):
        ips = [host]
    else:
        try:
            ips = sorted({info[4][0] for info in resolver(host, None)})
        except (socket.gaierror, UnicodeError):
            raise InvalidURLError("host_not_found", f"Could not resolve '{host}'. Check the domain.") from None
    for ip in ips:
        if _is_private(ip.split("%")[0]):
            raise InvalidURLError("blocked_host", "Private or local network addresses cannot be audited.")
    return ips


def assert_public_host(url: str, resolver=socket.getaddrinfo) -> None:
    """Refuse a start URL whose host resolves to a private/loopback address, with a clear
    error before any request. Every later connection is checked again in the crawler's
    HTTP client (redirect hops, www vs apex, DNS rebinding)."""
    public_ips(urlsplit(url).hostname or "", resolver)


def site_key(host: str) -> str:
    """'www.example.com' and 'example.com' are treated as the same site."""
    host = (host or "").lower()
    return host[4:] if host.startswith("www.") else host


# Marketing tracking parameters: same page, different URL.
TRACKING_PARAMS = ("utm_", "gclid", "fbclid", "msclkid", "mc_cid", "mc_eid", "_ga")


def _param_name(pair: str) -> str:
    return pair.split("=", 1)[0].lower()


def strip_params(url: str, names) -> str:
    """The URL without the query parameters in `names` (and without standard tracking ones)."""
    parts = urlsplit(url)
    kept = [p for p in parts.query.split("&")
            if p and not _param_name(p).startswith(TRACKING_PARAMS) and _param_name(p) not in names]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "&".join(kept), ""))


def dedup_key(url: str, ignored=frozenset()) -> str:
    """Key used to avoid crawling the same page twice: ignores a leading 'www.', standard
    tracking parameters (notebook.google.com/?utm_source=...) and the site-specific
    parameters in `ignored` (learned from canonical tags, see params_dropped_by_canonical)."""
    parts = urlsplit(strip_params(url, ignored))
    netloc = site_key(parts.hostname or "") + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, ""))


def params_dropped_by_canonical(url: str, canonical: str) -> set:
    """Parameters a page itself says do not change it: its canonical is the same path with
    those parameters removed. website.com links everywhere to '?source=SC&country=IN' and
    each such page declares the clean URL as canonical -> {'source', 'country'}."""
    a, b = urlsplit(url), urlsplit(canonical)
    if site_key(a.hostname or "") != site_key(b.hostname or "") or a.path.rstrip("/") != b.path.rstrip("/"):
        return set()
    own = {k.lower() for k, _ in parse_qsl(a.query, keep_blank_values=True)}
    kept = {k.lower() for k, _ in parse_qsl(b.query, keep_blank_values=True)}
    return own - kept if kept <= own else set()


def is_internal(url: str, site_host: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and site_key(parts.hostname or "") == site_key(site_host)


def resolve_link(base_url: str, href: str):
    """Absolute, normalised URL for an <a href>, or None for non-web links."""
    if href is None:
        return None
    href = href.strip()
    if not href or href.startswith("#"):
        return None
    lowered = href.lower()
    if lowered.startswith(("mailto:", "tel:", "javascript:", "data:", "sms:", "ftp:")):
        return None
    try:
        absolute = urljoin(base_url, href)
        parts = urlsplit(absolute)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return None
        return normalize_url(absolute)
    except ValueError:
        return None
