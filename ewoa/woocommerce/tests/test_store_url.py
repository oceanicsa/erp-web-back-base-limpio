import os

import pytest

from ewoa.woocommerce.utils.store_url import (
    humanize_store_connection_error,
    is_local_dev_store_host,
    normalize_store_url,
    resolve_query_string_auth,
)


@pytest.mark.parametrize(
    "host,expected",
    [
        ("localhost", True),
        ("127.0.0.1", True),
        ("pao.local", True),
        ("woo.test", True),
        ("mitienda.com", False),
        ("shop.example.co", False),
    ],
)
def test_is_local_dev_store_host(host, expected):
    assert is_local_dev_store_host(host) is expected


def test_normalize_store_url_production_unchanged(monkeypatch):
    monkeypatch.setenv("USE_DOCKER", "yes")
    url = "https://mitienda.com"
    assert normalize_store_url(url) == url


def test_normalize_store_url_localhost_to_docker_gateway(monkeypatch):
    monkeypatch.setenv("USE_DOCKER", "yes")
    assert (
        normalize_store_url("http://localhost:8080")
        == "http://host.docker.internal:8080"
    )


def test_normalize_store_url_local_domain_to_docker_gateway(monkeypatch):
    monkeypatch.setenv("USE_DOCKER", "yes")
    assert normalize_store_url("http://pao.local") == "http://host.docker.internal"


def test_normalize_store_url_explicit_alias(monkeypatch):
    monkeypatch.delenv("USE_DOCKER", raising=False)
    monkeypatch.setenv(
        "WOOCOMMERCE_STORE_HOST_ALIASES",
        "pao.local=192.168.10.5",
    )
    assert normalize_store_url("http://pao.local:8080") == "http://192.168.10.5:8080"


def test_resolve_query_string_auth():
    assert resolve_query_string_auth("http://localhost:8080") is True
    assert resolve_query_string_auth("https://mitienda.com") is False


def test_humanize_name_resolution(monkeypatch):
    monkeypatch.setenv("USE_DOCKER", "yes")
    exc = Exception(
        "HTTPConnectionPool(host='pao.local', port=80): Failed to resolve 'pao.local'"
    )
    msg = humanize_store_connection_error(exc)
    assert "pao.local" in msg
    assert "host.docker.internal" in msg
