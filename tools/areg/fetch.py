"""
areg.fetch — fetch a publisher-supplied URL without becoming a proxy into the
registry's own network (SPECIFICATION §J, "Requests made by the registry").

A registry that checks a definition at publish time requests a URL chosen by
the publisher. This fetcher:

- accepts https only, and host names of ASCII letters, digits, dots and
  hyphens, or IP address literals, so the name it checks is the name it
  connects to (no percent-encoding, no credentials);
- refuses hosts that resolve to loopback, private, link-local, reserved or
  otherwise non-public addresses, including IPv6 addresses that carry an IPv4
  address (NAT64, IPv4-compatible, 6to4, Teredo);
- follows at most three redirects, each to the same origin, and checks each;
- stops at a size limit and a limit on the total time spent reading.

It does not pin the address it checked: a host name that answers differently
between the check and the request can still get through. A production
registry should send these requests through an egress proxy or pin the
resolved address.
"""
from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

MAX_BYTES = 1 << 20
TIMEOUT = 10        # seconds for the whole body
SOCKET_TIMEOUT = 5  # seconds for any one network operation

_HOST = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*\.?")
_EMBEDS_IPV4 = [ipaddress.ip_network(net) for net in (
    "64:ff9b::/96", "64:ff9b:1::/48", "::/96", "2002::/16", "2001::/32")]


class FetchError(Exception):
    """The URL was refused or could not be fetched."""


def _origin(url: str) -> tuple[str, str, int]:
    parts = urlsplit(url)
    return parts.scheme.lower(), (parts.hostname or "").lower(), parts.port or 443


def _public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return _public(address.ipv4_mapped)
        if any(address in net for net in _EMBEDS_IPV4):
            return False
    return address.is_global and not address.is_multicast


def check_url(url: str) -> None:
    """Raise FetchError unless *url* is https and its host resolves to public addresses only."""
    try:
        parts = urlsplit(url)
        port = parts.port or 443
    except ValueError as error:
        raise FetchError(f"not a usable URL: {error}") from error
    if parts.scheme != "https" or not parts.hostname:
        raise FetchError("only https URLs are fetched")
    if "@" in parts.netloc:
        raise FetchError("URLs with credentials are not fetched")
    host = parts.hostname
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
        if not _HOST.fullmatch(host) or len(host) > 253:
            raise FetchError("the host must be written in ASCII letters, digits, dots and hyphens")
    if literal is not None and not _public(literal):
        raise FetchError(f"host is a non-public address: {host}")
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError) as error:
        raise FetchError(f"host does not resolve: {host}") from error
    for info in found:
        address = ipaddress.ip_address(info[4][0].split("%")[0])
        if not _public(address):
            raise FetchError(f"host resolves to a non-public address: {host}")


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if _origin(newurl) != _origin(req.full_url):
            raise FetchError(f"redirect to another origin refused: {newurl}")
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def guarded_fetch(url: str, max_bytes: int = MAX_BYTES, timeout: float = TIMEOUT) -> bytes:
    """Return the body at *url*, or raise FetchError."""
    check_url(url)
    opener = urllib.request.build_opener(_CheckedRedirects, urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, headers={"Accept": "application/json, */*;q=0.1",
                                                   "User-Agent": "areg-reference-registry"})
    deadline = time.monotonic() + timeout
    body = bytearray()
    try:
        with opener.open(request, timeout=min(SOCKET_TIMEOUT, timeout)) as response:
            while True:
                if time.monotonic() > deadline:
                    raise FetchError(f"{url} took longer than {timeout} seconds")
                chunk = response.read1(65536)
                if not chunk:
                    break
                body += chunk
                if len(body) > max_bytes:
                    raise FetchError(f"{url} is larger than {max_bytes} bytes")
    except FetchError:
        raise
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as error:
        raise FetchError(f"could not fetch {url}: {error}") from error
    return bytes(body)

