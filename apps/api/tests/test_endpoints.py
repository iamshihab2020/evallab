"""The address checks for a custom endpoint: each refused class, and the settings."""

from __future__ import annotations

import pytest

from src.config import settings
from src.services.endpoints import (
    Endpoint,
    EndpointError,
    check_public,
    normalize,
    provider_label,
    validate,
)
from src.services.manifest import agent_provider


def _resolver(*addresses: str):
    calls: list[str] = []

    async def resolve(host: str, _port: int) -> list[str]:
        calls.append(host)
        return list(addresses)

    resolve.calls = calls  # type: ignore[attr-defined]
    return resolve


async def _never(_host: str, _port: int) -> list[str]:
    raise AssertionError("must not resolve")


@pytest.fixture
def enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ALLOW_CUSTOM_ENDPOINTS", True)
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_ENDPOINTS", False)


def test_an_address_is_stored_as_scheme_host_port_and_path() -> None:
    assert normalize(" https://API.Example.com/v1/ ", allow_private=False) == (
        "https://api.example.com/v1"
    )
    assert normalize("https://example.com:8443/openai/v1", allow_private=False) == (
        "https://example.com:8443/openai/v1"
    )
    assert normalize("https://[2001:db8::1]:8000/v1", allow_private=False) == (
        "https://[2001:db8::1]:8000/v1"
    )


@pytest.mark.parametrize(
    ("url", "rule"),
    [
        ("http://api.example.com/v1", "must use https"),
        ("ftp://api.example.com/v1", "must start with https://"),
        ("api.example.com/v1", "must start with https://"),
        ("https://user:pass@api.example.com/v1", "user name or password"),
        ("https://token@api.example.com/v1", "user name or password"),
        ("https://api.example.com/v1?key=abc", "query string"),
        ("https://api.example.com/v1#frag", "fragment"),
        ("https:///v1", "no host"),
        ("https://api.example.com:99999/v1", "port"),
        ("https://api.exa mple.com/v1", "spaces"),
        ("", "base URL"),
    ],
)
def test_each_malformed_address_is_refused_by_name(url: str, rule: str) -> None:
    with pytest.raises(EndpointError, match=rule):
        normalize(url, allow_private=False)


def test_plain_http_is_allowed_only_with_private_endpoints() -> None:
    assert normalize("http://localhost:11434/v1", allow_private=True) == (
        "http://localhost:11434/v1"
    )
    # The other rules still hold.
    with pytest.raises(EndpointError, match="user name"):
        normalize("http://a:b@localhost:11434/v1", allow_private=True)


@pytest.mark.parametrize(
    ("address", "kind"),
    [
        ("127.0.0.1", "loopback"),
        ("::1", "loopback"),
        ("10.1.2.3", "private"),
        ("172.16.0.9", "private"),
        ("192.168.1.20", "private"),
        ("fd00::1", "private"),
        # The cloud metadata address.
        ("169.254.169.254", "link-local"),
        ("fe80::1", "link-local"),
        ("224.0.0.1", "multicast"),
        ("ff02::1", "multicast"),
        ("0.0.0.0", "unspecified"),
        ("::", "unspecified"),
        ("240.0.0.1", "reserved"),
        # IPv6 forms of an IPv4 address reach that address.
        ("::ffff:127.0.0.1", "loopback"),
        ("2002:a00:1::", "private"),
        # Carrier-grade NAT: not private in Python's sense, not public either.
        ("100.64.0.1", "non-public"),
    ],
)
async def test_every_non_public_class_is_refused(address: str, kind: str) -> None:
    with pytest.raises(EndpointError, match=f"a {kind} address"):
        await check_public("https://model.example.com/v1", resolve=_resolver(address))


async def test_an_ip_literal_is_checked_without_resolving() -> None:
    with pytest.raises(EndpointError, match="loopback"):
        await check_public("https://127.0.0.1:8000/v1", resolve=_never)
    await check_public("https://8.8.8.8/v1", resolve=_never)


async def test_one_private_address_among_public_ones_is_enough_to_refuse() -> None:
    with pytest.raises(EndpointError, match="10.0.0.5"):
        await check_public("https://x.example.com/v1", resolve=_resolver("8.8.8.8", "10.0.0.5"))


async def test_a_public_host_passes() -> None:
    resolve = _resolver("8.8.8.8", "2001:4860:4860::8888")
    await check_public("https://api.example.com/v1", resolve=resolve)
    assert resolve.calls == ["api.example.com"]  # type: ignore[attr-defined]


async def test_a_host_that_does_not_resolve_is_refused() -> None:
    async def fails(_host: str, _port: int) -> list[str]:
        raise OSError("no such host")

    with pytest.raises(EndpointError, match="could not be found"):
        await check_public("https://nowhere.invalid/v1", resolve=fails)


async def test_endpoints_are_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ALLOW_CUSTOM_ENDPOINTS", False)
    with pytest.raises(EndpointError, match="turned off"):
        await validate("https://api.example.com/v1", resolve=_never)


async def test_validate_resolves_and_refuses_a_private_host(enabled: None) -> None:
    with pytest.raises(EndpointError, match="private"):
        await validate("https://intranet.example.com/v1", resolve=_resolver("192.168.0.4"))
    assert await validate("https://api.example.com/v1/", resolve=_resolver("8.8.8.8")) == (
        "https://api.example.com/v1"
    )


async def test_private_endpoints_allow_localhost_without_resolving(
    enabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_ENDPOINTS", True)
    assert await validate("http://localhost:11434/v1", resolve=_never) == (
        "http://localhost:11434/v1"
    )


def test_the_hashed_provider_names_the_host_and_port() -> None:
    assert provider_label("https://api.example.com/v1") == "custom:api.example.com"
    assert provider_label("http://localhost:11434/v1") == "custom:localhost:11434"
    assert provider_label("https://[2001:db8::1]:8000/v1") == "custom:[2001:db8::1]:8000"
    # A run with an endpoint is recorded there, whatever its agent is.
    assert agent_provider(None, "http://localhost:11434/v1") == "custom:localhost:11434"
    assert agent_provider(None) == "groq"


def test_the_key_never_appears_in_a_repr() -> None:
    endpoint = Endpoint(base_url="https://api.example.com/v1", api_key="sk-test-123456789")
    assert "sk-test-123456789" not in repr(endpoint)
    assert "sk-test-123456789" not in str(endpoint)
    assert "sk-test-123456789" not in endpoint.fingerprint


def test_a_fingerprint_tells_keys_and_addresses_apart() -> None:
    a = Endpoint(base_url="https://api.example.com/v1", api_key="key-one-long")
    assert a.fingerprint == Endpoint(a.base_url, "key-one-long", rpm=5).fingerprint
    assert a.fingerprint != Endpoint(a.base_url, "key-two-long").fingerprint
    assert a.fingerprint != Endpoint("https://other.example.com/v1", "key-one-long").fingerprint


def test_a_key_is_taken_out_of_error_text() -> None:
    endpoint = Endpoint(base_url="https://api.example.com/v1", api_key="sk-test-123456789")
    text = "Error code: 401 - {'error': 'bad key sk-test-123456789'}"
    assert endpoint.redact(text) == "Error code: 401 - {'error': 'bad key [key]'}"
    # A throwaway key for a server that ignores it is left alone.
    short = Endpoint(base_url="http://localhost:11434/v1", api_key="x")
    assert short.redact("max tokens exceeded") == "max tokens exceeded"
