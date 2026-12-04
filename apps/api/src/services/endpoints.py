"""An OpenAI-compatible address a run's agent is called at, and the checks on it.

A run normally calls its agent on Groq. With ALLOW_CUSTOM_ENDPOINTS on, the
owner can name another address (a provider, or a local Ollama or vLLM server)
and a key for that one run. The judge stays on Groq, so both sides of a swap
share one judge.

The risk is server-side request forgery: a hosted API told to call any address
would reach its own loopback, its private network and the cloud metadata
address, and store the reply as an output. So an address must use https, carry
no user name, password, query or fragment, and resolve only to public
addresses. ALLOW_PRIVATE_ENDPOINTS lifts the last two rules, for an API on the
same machine as the model server. Redirects are not followed (services/llm.py),
and the check runs again when the run starts.

Not closed: DNS rebinding. A host can resolve to a public address for the check
and a private one for the call. Checking twice narrows the gap; closing it
means connecting to the checked address directly.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ..config import settings

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

# Keys shorter than this are not redacted from error text: Ollama ignores the
# key, so it is often "x" or "ollama", and replacing every "x" would garble the
# message without protecting anything.
_REDACT_FROM = 8


class EndpointError(ValueError):
    """The address breaks a rule; the message names the rule."""


@dataclass(frozen=True)
class Endpoint:
    """Where to call a run's agent. The key never appears in a repr or a log."""

    base_url: str
    api_key: str = field(repr=False)
    rpm: int = 60

    @property
    def fingerprint(self) -> str:
        """Names this address and key without revealing the key."""
        digest = hashlib.sha256(f"{self.base_url}\n{self.api_key}".encode())
        return digest.hexdigest()[:16]

    def redact(self, text: str) -> str:
        """``text`` with the key taken out, for errors a server may echo it in."""
        if len(self.api_key) < _REDACT_FROM:
            return text
        return text.replace(self.api_key, "[key]")


def normalize(url: str, *, allow_private: bool) -> str:
    """The address as stored: scheme, host, port and path. Raises EndpointError."""
    url = url.strip()
    if not url:
        raise EndpointError("Give the endpoint's base URL, such as https://api.example.com/v1.")
    if any(c.isspace() or ord(c) < 32 for c in url):
        raise EndpointError("The address must not contain spaces or control characters.")
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in ("https", "http"):
        raise EndpointError("The address must start with https://.")
    if scheme == "http" and not allow_private:
        raise EndpointError(
            "The address must use https. Plain http is allowed only when "
            "ALLOW_PRIVATE_ENDPOINTS is on, for a model server on the same machine."
        )
    if "@" in parts.netloc:
        raise EndpointError(
            "The address must not carry a user name or password; put the key in the key field."
        )
    if parts.query or parts.fragment:
        raise EndpointError("The address must not carry a query string or a fragment.")
    host = parts.hostname
    if not host:
        raise EndpointError("The address has no host.")
    try:
        port = parts.port
    except ValueError as e:
        raise EndpointError("The port must be a number from 1 to 65535.") from e
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc += f":{port}"
    return f"{scheme}://{netloc}{parts.path.rstrip('/')}"


def provider_label(base_url: str) -> str:
    """The hashed provider of a run on this address: ``custom:<host[:port]>``.

    The same model name on two hosts is two configurations, so the host is in
    the hash. The path and scheme are not: they do not change which server
    answered.
    """
    parts = urlsplit(base_url)
    host = parts.hostname or ""
    label = f"[{host}]" if ":" in host else host
    if parts.port is not None:
        label += f":{parts.port}"
    return f"custom:{label}"


def _blocked(ip: IPAddress) -> str | None:
    """Why this address may not be called on a hosted API, or None if public."""
    if isinstance(ip, ipaddress.IPv6Address):
        # An IPv6 form of an IPv4 address reaches that IPv4 address.
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is not None:
            return _blocked(embedded)
    checks = (
        ("unspecified", ip.is_unspecified),
        ("loopback", ip.is_loopback),
        ("link-local", ip.is_link_local),
        ("multicast", ip.is_multicast),
        # Before "private": Python counts the reserved 240/4 as private too.
        ("reserved", ip.is_reserved),
        ("private", ip.is_private),
    )
    for name, hit in checks:
        if hit:
            return name
    # Shared (100.64/10), documentation and other special ranges are not
    # "private" in Python's sense, but they are not the public internet either.
    return None if ip.is_global else "non-public"


Resolver = Callable[[str, int], Awaitable[list[str]]]


async def _resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


async def check_public(base_url: str, *, resolve: Resolver = _resolve) -> None:
    """Refuse an address whose host is, or resolves to, a non-public address."""
    parts = urlsplit(base_url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        try:
            addresses = await resolve(host, port)
        except OSError as e:
            raise EndpointError(f"The host {host} could not be found.") from e
    if not addresses:
        raise EndpointError(f"The host {host} could not be found.")
    for address in addresses:
        # A scoped IPv6 address ("fe80::1%eth0") names the interface after "%".
        ip = ipaddress.ip_address(address.split("%", 1)[0])
        reason = _blocked(ip)
        if reason is not None:
            raise EndpointError(
                f"{host} resolves to {ip}, a {reason} address. This server calls "
                "public addresses only."
            )


async def validate(url: str, *, resolve: Resolver = _resolve) -> str:
    """Every check, in order, with the server's settings. Returns the stored form."""
    if not settings.ALLOW_CUSTOM_ENDPOINTS:
        raise EndpointError(
            "Custom endpoints are turned off on this server. Set ALLOW_CUSTOM_ENDPOINTS=true "
            "to call a model outside Groq."
        )
    allow_private = settings.ALLOW_PRIVATE_ENDPOINTS
    base_url = normalize(url, allow_private=allow_private)
    if not allow_private:
        await check_public(base_url, resolve=resolve)
    return base_url
