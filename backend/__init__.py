"""Flask 应用工厂：注册蓝图、统一异常处理、安全响应头与前端页面入口。"""

from __future__ import annotations

from datetime import timedelta

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from .config import FRONTEND_DIR, Settings, load_settings
from .db.connection import Database
from .db.errors import ApiError
from .services.rate_limit import RateLimiter

CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


def create_app(settings: Settings | None = None, db: Database | None = None) -> Flask:
    """创建应用；测试可注入 Settings 与 Database，默认读取本地 .env。"""
    settings = settings or load_settings()
    app = Flask(
        __name__,
        static_folder=str(FRONTEND_DIR / "static"),
        static_url_path="/static",
    )
    app.config.update(
        SECRET_KEY=settings.secret_key,
        SESSION_COOKIE_NAME="parcel_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=settings.session_cookie_secure,
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=settings.session_minutes),
        MAX_CONTENT_LENGTH=1024 * 1024,
    )
    app.json.ensure_ascii = False
    app.extensions["parcel_settings"] = settings
    app.extensions["parcel_db"] = db or Database(settings.database_url)
    app.extensions["parcel_limiter"] = RateLimiter()

    from .api import admin, auth, exceptions, me, parcels, reference, stats

    app.register_blueprint(auth.bp)
    app.register_blueprint(me.bp)
    app.register_blueprint(parcels.bp)
    app.register_blueprint(exceptions.bp)
    app.register_blueprint(stats.bp)
    app.register_blueprint(reference.bp)
    app.register_blueprint(admin.bp)

    @app.get("/")
    def index_page():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.get("/customer.html")
    def customer_page():
        return send_from_directory(FRONTEND_DIR, "customer.html")

    @app.get("/staff.html")
    def staff_page():
        return send_from_directory(FRONTEND_DIR, "staff.html")

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Content-Security-Policy", CSP)
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif response.mimetype == "text/html":
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.errorhandler(ApiError)
    def handle_api_error(error: ApiError):
        return (
            jsonify({"code": error.status, "data": error.data, "message": error.message}),
            error.status,
        )

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        if request.path.startswith("/api/"):
            messages = {404: "接口不存在", 405: "请求方法不允许", 413: "请求体过大"}
            status = error.code or 500
            return (
                jsonify(
                    {"code": status, "data": None, "message": messages.get(status, "请求失败")}
                ),
                status,
            )
        return error

    @app.errorhandler(Exception)
    def handle_unexpected(error: Exception):
        if isinstance(error, HTTPException):
            return handle_http_error(error)
        app.logger.exception("Unhandled error on %s %s", request.method, request.path)
        if request.path.startswith("/api/"):
            return (
                jsonify({"code": 500, "data": None, "message": "服务器内部错误"}),
                500,
            )
        return "服务器内部错误", 500

    return app
