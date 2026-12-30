"""Small URL helpers shared by the server and the manager."""
from __future__ import annotations

import ipaddress
import unicodedata
from typing import Optional
from urllib.parse import SplitResult, parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

_FULL_STOPS = str.maketrans({"\u3002": ".", "\uff61": "."})


def split_as_a_browser(url: str) -> SplitResult:
    """urlsplit, after what a browser does to an http(s) address and Python does not: a backslash before the query is a slash,
    and however many slashes follow the colon count as two. Without this `https://evil.example\\@good.example/` reads as good."""
    scheme, colon, rest = url.strip().partition(":")
    if colon and scheme.lower() in ("http", "https"):
        cut = min(i for i in (rest.find("?"), rest.find("#"), len(rest)) if i >= 0)
        url = scheme + "://" + rest[:cut].replace("\\", "/").lstrip("/") + rest[cut:]
    return urlsplit(url)


def _as_ipv4(host: str) -> Optional[str]:
    """The dotted form of a host that a browser reads as an IPv4 address (0x7f000001, 127.1, 017700000001), else None."""
    parts = host.split(".")
    if parts and parts[-1] == "":
        parts.pop()
    if not 1 <= len(parts) <= 4:
        return None
    numbers = []
    for part in parts:
        if part.startswith("0x"):
            digits, base = part[2:] or "0", 16
        elif len(part) > 1 and part.startswith("0"):
            digits, base = part[1:], 8
        else:
            digits, base = part, 10
        if not digits or len(digits) > 20 or any(c not in "0123456789abcdef"[:base] for c in digits):
            return None
        numbers.append(int(digits, base))
    if any(n > 255 for n in numbers[:-1]) or numbers[-1] >= 256 ** (5 - len(numbers)):
        return None
    return str(ipaddress.IPv4Address(numbers[-1] + sum(n << (8 * (3 - i)) for i, n in enumerate(numbers[:-1]))))


def real_host(host: str) -> str:
    """The host a browser or the HTTP library goes to for a host written like this: %xx decoded, characters that cannot be seen
    dropped, full-width letters, digits and full stops folded into plain ones, and a number written any way as an address."""
    name = "".join(c for c in unquote(host) if unicodedata.category(c) != "Cf")
    name = unicodedata.normalize("NFKC", name).translate(_FULL_STOPS).lower()
    return _as_ipv4(name) or name


def append_params(url: str, extra: str) -> str:
    """Add `a=1&b=2` to a URL's query. Keys the URL already has are left alone (never overwritten)."""
    extra = extra.strip().lstrip("?&")
    if not extra:
        return url
    p = urlsplit(url)
    have = {k for k, _ in parse_qsl(p.query, keep_blank_values=True)}
    new = [(k, v) for k, v in parse_qsl(extra, keep_blank_values=True) if k not in have]
    if not new:
        return url
    query = (p.query + "&" if p.query else "") + urlencode(new)
    return urlunsplit((p.scheme, p.netloc, p.path, query, p.fragment))


def quote_token(token: str) -> str:
    """Percent-encode a path token so vanity tokens like /今天不想上班 are valid in links and Location headers."""
    return quote(token, safe="")
