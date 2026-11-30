"""The MCP transport's DNS-rebinding allowlist must follow the deployment, not the SDK's loopback seed.

mcp 2.x switches DNS-rebinding protection ON when ``streamable_http_app()`` is called with the default
``host="127.0.0.1"`` and seeds the allowlist with loopback only. A server bound to ``0.0.0.0`` is
reached by LAN IP, tailnet IP or a front-door name — the whole point of mounting MCP over HTTP — and
the transport answered ``421 Invalid Host header`` to all of them (measured 2026-11-30 against
``http://10.88.15.208:8812/mcp``, while the same request to ``127.0.0.1:8812`` passed).

``S2DOCS_MCP_ALLOWED_HOSTS`` / ``S2DOCS_MCP_ALLOWED_ORIGINS`` (comma-separated, ``host`` or ``host:*``)
seed that allowlist. Unset keeps the guard on with exactly the loopback set the SDK used before, so no
deployment widens by accident.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from s2docs.api.app import create_app
from s2docs.config import get_settings

LAN = "10.88.15.208:8812"
NAME = "s2docs.cpompa.com"
INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2024-11-05",
        "capabilities": {},
        "clientInfo": {"name": "probe", "version": "0"},
    },
}
ACCEPT = {"Accept": "application/json, text/event-stream"}


@pytest.fixture
def mcp_client(tmp_path, monkeypatch):
    """Build a TestClient; pass S2DOCS_MCP_ALLOWED_* as kwargs to set them for that build only."""

    def make(**env: str) -> TestClient:
        for key in ("S2DOCS_MCP_ALLOWED_HOSTS", "S2DOCS_MCP_ALLOWED_ORIGINS"):
            monkeypatch.delenv(key, raising=False)
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()
        return TestClient(create_app(tmp_path / "hosts.db"))

    yield make
    get_settings.cache_clear()


def test_loopback_host_is_accepted_without_any_configuration(mcp_client):
    with mcp_client() as c:
        r = c.post("/mcp", json=INIT, headers={**ACCEPT, "host": "127.0.0.1:8812"})
        assert r.status_code == 200
        assert '"jsonrpc"' in r.text


def test_lan_host_is_rejected_until_it_is_declared(mcp_client):
    with mcp_client() as c:
        assert c.post("/mcp", json=INIT, headers={**ACCEPT, "host": LAN}).status_code == 421

    with mcp_client(S2DOCS_MCP_ALLOWED_HOSTS=f"127.0.0.1:*,{LAN}") as c:
        r = c.post("/mcp", json=INIT, headers={**ACCEPT, "host": LAN})
        assert r.status_code == 200
        assert '"jsonrpc"' in r.text


def test_wildcard_port_pattern_matches_any_port(mcp_client):
    with mcp_client(S2DOCS_MCP_ALLOWED_HOSTS="10.88.15.208:*") as c:
        for host in ("10.88.15.208:8812", "10.88.15.208:9999"):
            r = c.post("/mcp", json=INIT, headers={**ACCEPT, "host": host})
            assert r.status_code == 200, host


def test_a_front_door_name_works_with_and_without_a_port(mcp_client):
    with mcp_client(S2DOCS_MCP_ALLOWED_HOSTS=f"{NAME},{NAME}:*") as c:
        for host in (NAME, f"{NAME}:443"):
            r = c.post("/mcp", json=INIT, headers={**ACCEPT, "host": host})
            assert r.status_code == 200, host


def test_declaring_hosts_does_not_open_the_guard(mcp_client):
    with mcp_client(S2DOCS_MCP_ALLOWED_HOSTS=NAME) as c:
        r = c.post("/mcp", json=INIT, headers={**ACCEPT, "host": "evil.example"})
        assert r.status_code == 421
        assert "host" in r.text.lower()


def test_origin_header_follows_the_declared_origins(mcp_client):
    origin = f"https://{NAME}"
    with mcp_client(S2DOCS_MCP_ALLOWED_HOSTS=NAME) as c:
        r = c.post("/mcp", json=INIT, headers={**ACCEPT, "host": NAME, "origin": origin})
        assert r.status_code == 403  # declared host, origin not yet declared

    with mcp_client(S2DOCS_MCP_ALLOWED_HOSTS=NAME, S2DOCS_MCP_ALLOWED_ORIGINS=origin) as c:
        r = c.post("/mcp", json=INIT, headers={**ACCEPT, "host": NAME, "origin": origin})
        assert r.status_code == 200


def test_env_list_parsing_trims_blanks_and_keeps_defaults_when_unset(monkeypatch):
    get_settings.cache_clear()
    try:
        assert get_settings().mcp_allowed_hosts == ("127.0.0.1:*", "localhost:*", "[::1]:*")
        monkeypatch.setenv("S2DOCS_MCP_ALLOWED_HOSTS", f" {NAME} , ,10.88.15.208:* ")
        get_settings.cache_clear()
        assert get_settings().mcp_allowed_hosts == (NAME, "10.88.15.208:*")
    finally:
        monkeypatch.delenv("S2DOCS_MCP_ALLOWED_HOSTS", raising=False)
        get_settings.cache_clear()
