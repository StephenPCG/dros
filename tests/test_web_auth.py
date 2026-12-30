from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from dros.settings import DrosSettings, WebSettings
from dros.web.app import create_app
from dros.web.auth import WebAuthStore


def _settings(tmp_path: Path) -> DrosSettings:
    return DrosSettings(web=WebSettings(authDb=tmp_path / "web-auth.sqlite3"))


def test_login_sets_session_cookie_and_me_returns_user(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = WebAuthStore(settings.web.auth_db)
    store.create_user("alice", "secret")
    client = TestClient(create_app(settings))

    login = client.post(
        "/api/auth/login",
        json={"username": "alice", "password": "secret", "remember": False},
    )

    assert login.status_code == 200
    assert login.json() == {"username": "alice"}
    cookie = login.headers["set-cookie"]
    assert "dros_session=" in cookie
    assert "Max-Age" not in cookie

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == {"authenticated": True, "username": "alice"}


def test_long_login_cookie_lasts_90_days(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = WebAuthStore(settings.web.auth_db)
    store.create_user("alice", "secret")
    client = TestClient(create_app(settings))

    login = client.post(
        "/api/auth/login",
        json={"username": "alice", "password": "secret", "remember": True},
    )

    assert login.status_code == 200
    assert "Max-Age=7776000" in login.headers["set-cookie"]


def test_logout_removes_server_session(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = WebAuthStore(settings.web.auth_db)
    store.create_user("alice", "secret")
    client = TestClient(create_app(settings))
    assert client.post(
        "/api/auth/login",
        json={"username": "alice", "password": "secret", "remember": True},
    ).status_code == 200

    logout = client.post("/api/auth/logout")

    assert logout.status_code == 200
    assert logout.json() == {"ok": True}
    assert client.get("/api/auth/me").json() == {"authenticated": False}


def test_login_rejects_wrong_password(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = WebAuthStore(settings.web.auth_db)
    store.create_user("alice", "secret")
    client = TestClient(create_app(settings))

    response = client.post(
        "/api/auth/login",
        json={"username": "alice", "password": "bad", "remember": True},
    )

    assert response.status_code == 401
    assert client.get("/api/auth/me").json() == {"authenticated": False}


def test_readonly_monitor_disabled_by_default(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    client = TestClient(create_app(settings))

    assert client.get("/api/monitor/summary").status_code == 401
    assert client.get("/api/monitor/rrd/targets").status_code == 401


def test_readonly_monitor_empty_allow_cidrs_stays_locked(tmp_path: Path) -> None:
    settings = DrosSettings(
        web=WebSettings(
            authDb=tmp_path / "web-auth.sqlite3",
            readonlyMonitor={"enabled": True, "allowCidrs": []},
        )
    )
    client = TestClient(create_app(settings), client=("192.0.2.10", 50000))

    assert client.get("/api/monitor/summary").status_code == 401
    assert client.get("/api/monitor/rrd/targets").status_code == 401


def test_readonly_monitor_allows_only_configured_cidrs_on_read_routes(tmp_path: Path) -> None:
    settings = DrosSettings(
        web=WebSettings(
            authDb=tmp_path / "web-auth.sqlite3",
            readonlyMonitor={
                "enabled": True,
                "allowCidrs": ["192.0.2.0/24"],
                "trustedProxyCidrs": ["127.0.0.1/32"],
            },
        )
    )
    proxy_client = TestClient(create_app(settings), client=("127.0.0.1", 50000))

    assert (
        proxy_client.get("/api/monitor/rrd/targets", headers={"X-Real-IP": "192.0.2.10"}).status_code
        == 200
    )
    assert (
        proxy_client.get(
            "/api/monitor/summary",
            headers={"X-Forwarded-For": "198.51.100.5, 192.0.2.10"},
        ).status_code
        == 200
    )

    # Disallowed client IP or spoofed leftmost XFF hop must be rejected.
    assert (
        proxy_client.get("/api/monitor/summary", headers={"X-Real-IP": "198.51.100.9"}).status_code
        == 401
    )
    assert (
        proxy_client.get(
            "/api/monitor/summary",
            headers={"X-Forwarded-For": "192.0.2.10, 198.51.100.9"},
        ).status_code
        == 401
    )

    # Write and sensitive endpoints still require full login.
    assert (
        proxy_client.put(
            "/api/monitor/dashboards",
            headers={"X-Real-IP": "192.0.2.10"},
            json={"version": 1, "dashboards": []},
        ).status_code
        == 401
    )
    assert (
        proxy_client.get("/api/openvpn/instances", headers={"X-Real-IP": "192.0.2.10"}).status_code
        == 401
    )
    assert (
        proxy_client.get("/api/logs/invocations", headers={"X-Real-IP": "192.0.2.10"}).status_code
        == 401
    )


def test_readonly_monitor_ignores_proxy_headers_from_untrusted_peer(tmp_path: Path) -> None:
    settings = DrosSettings(
        web=WebSettings(
            authDb=tmp_path / "web-auth.sqlite3",
            readonlyMonitor={
                "enabled": True,
                "allowCidrs": ["192.0.2.0/24"],
                "trustedProxyCidrs": [],
            },
        )
    )
    direct_client = TestClient(create_app(settings), client=("198.51.100.9", 50000))

    assert (
        direct_client.get(
            "/api/monitor/summary",
            headers={"X-Real-IP": "192.0.2.10", "X-Forwarded-For": "192.0.2.10"},
        ).status_code
        == 401
    )
    allowed_direct = TestClient(create_app(settings), client=("192.0.2.20", 50000))
    assert allowed_direct.get("/api/monitor/rrd/targets").status_code == 200
