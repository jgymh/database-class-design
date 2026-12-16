"""应用工厂：页面入口、安全响应头、统一错误体与页面 CSP 兼容性。"""

from __future__ import annotations

from pathlib import Path

from backend import create_app
from backend.config import FRONTEND_DIR, Settings

TEST_SETTINGS = Settings(
    database_url="postgresql://unused:unused@127.0.0.1:1/unused",
    secret_key="test-secret-key-for-unit-tests",
    hmac_key=bytes.fromhex("11" * 32),
    aes_key=bytes.fromhex("22" * 32),
)


def make_client():
    app = create_app(settings=TEST_SETTINGS)
    app.config.update(TESTING=True)
    return app.test_client()


def test_pages_served_with_security_headers():
    client = make_client()
    for path in ("/", "/customer.html", "/staff.html"):
        resp = client.get(path)
        assert resp.status_code == 200
        assert "text/html" in resp.mimetype
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        assert resp.headers["X-Frame-Options"] == "DENY"
        assert resp.headers["Referrer-Policy"] == "no-referrer"
        csp = resp.headers["Content-Security-Policy"]
        assert "default-src 'self'" in csp
        assert "style-src 'self'" in csp
        assert "script-src 'self'" in csp
        assert resp.headers["Cache-Control"] == "no-cache"


def test_static_assets_served():
    client = make_client()
    for path in (
        "/static/css/app.css",
        "/static/js/config.js",
        "/static/js/api.js",
        "/static/js/login.js",
        "/static/js/customer.js",
        "/static/js/staff.js",
        "/static/favicon.svg",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, path


def test_unknown_api_returns_unified_404():
    client = make_client()
    resp = client.get("/api/not-exists")
    assert resp.status_code == 404
    body = resp.get_json()
    assert body["code"] == 404
    assert body["data"] is None
    assert "接口不存在" in body["message"]
    assert resp.headers["Cache-Control"] == "no-store"


def test_unauthenticated_api_returns_401():
    client = make_client()
    for path in ("/api/auth/me", "/api/parcels", "/api/admin/audit_logs"):
        resp = client.get(path)
        assert resp.status_code == 401
        body = resp.get_json()
        assert body["code"] == 401
        assert body["data"] is None


def test_html_pages_respect_self_only_csp():
    """页面不得包含内联脚本、内联事件处理器或内联 style 属性。"""
    for name in ("index.html", "customer.html", "staff.html"):
        html = (Path(FRONTEND_DIR) / name).read_text(encoding="utf-8")
        assert " style=" not in html, name
        assert "onclick=" not in html, name
        assert "javascript:" not in html, name
        assert "<script>" not in html, name
        assert 'src="/static/js/' in html, name
