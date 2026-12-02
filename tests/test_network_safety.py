"""Network safety of the real HTTP client: SSRF on every connection, size cap, download deadline.

The SSRF tests run a real HTTP server on 127.0.0.1 and check that it never receives a request.
No test touches the outside network.
"""
import http.server
import socket
import threading
import time

import httpx
import pytest

from seo_audit import config
from seo_audit.crawler import PublicOnlyBackend, fetch, make_client
from seo_audit.link_checker import _check_one


@pytest.fixture
def local_server():
    """An HTTP server on 127.0.0.1 that records every request it receives."""
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.send_header("content-type", "text/html")
            self.end_headers()
            self.wfile.write(b"<title>internal admin panel</title>")

        do_HEAD = do_GET

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1], hits
    server.shutdown()


def _client_resolving(mapping):
    """The production client, with DNS answered from `mapping` instead of the real resolver."""
    def resolver(host, port):
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (mapping[host], 0))]
    client = make_client()
    client._transport._pool._network_backend = PublicOnlyBackend(resolver)
    return client


def test_client_refuses_loopback_and_metadata_addresses(local_server):
    port, hits = local_server
    with make_client() as client:
        for url in (f"http://127.0.0.1:{port}/", "http://169.254.169.254/latest/meta-data", "http://[::1]/"):
            result, body = fetch(client, url)
            assert result.status is None and body is None
            assert result.error == "network_error: blocked_private_address"
    assert hits == []


def test_public_looking_name_resolving_to_private_ip_is_refused(local_server):
    # www.site.test -> 127.0.0.1 while the start URL site.test was public: the case the
    # start-URL check alone missed. Covers redirect hops too: each hop opens a connection here.
    port, hits = local_server
    with _client_resolving({"www.site.test": "127.0.0.1"}) as client:
        result, _ = fetch(client, f"http://www.site.test:{port}/admin")
        assert result.error == "network_error: blocked_private_address"
        assert _check_one(client, f"http://www.site.test:{port}/admin") == (None, "blocked_private_address")
    assert hits == []


def _slow_html_site(chunks, pause):
    produced = []

    def body():
        for i in range(chunks):
            time.sleep(pause)
            produced.append(i)
            yield b"<p>" + b"x" * 100 + b"</p>"

    def handler(request):
        return httpx.Response(200, headers={"content-type": "text/html"}, content=body())
    return make_client(transport=httpx.MockTransport(handler)), produced


def test_page_that_trickles_bytes_times_out(monkeypatch):
    monkeypatch.setattr(config, "FETCH_DEADLINE_SECONDS", 0.2)
    client, produced = _slow_html_site(chunks=50, pause=0.05)
    started = time.monotonic()
    result, body = fetch(client, "https://shop.example.com/slow")
    assert result.error == "timeout" and body is None
    assert time.monotonic() - started < 1.0
    assert len(produced) < 50


def test_oversized_page_is_not_downloaded_in_full(monkeypatch):
    monkeypatch.setattr(config, "MAX_HTML_BYTES", 500)
    client, produced = _slow_html_site(chunks=100, pause=0)
    result, body = fetch(client, "https://shop.example.com/huge")
    assert result.status == 200 and body is None
    assert len(produced) < 100
