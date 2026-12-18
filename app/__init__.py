"""DecentralizingHealthcare application factory."""
import sqlite3

from flask import Flask, jsonify, render_template, request
from sqlalchemy import event
from sqlalchemy.engine import Engine

from .config import BASE_DIR, Config
from .extensions import csrf, db


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _record):
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(config_object=None):
    app = Flask(__name__, instance_path=str(BASE_DIR / "instance"))
    app.config.from_object(config_object or Config)

    if not app.config.get("SECRET_KEY"):
        raise RuntimeError(
            "SECRET_KEY is not set. Copy .env.example to .env and fill it in."
        )
    from .services import file_storage

    try:
        app.extensions["fernet"] = file_storage.make_fernet(app.config.get("FILE_ENCRYPTION_KEY") or "")
    except (ValueError, TypeError):
        raise RuntimeError(
            "FILE_ENCRYPTION_KEY is missing or invalid. Generate one with:\n"
            '  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        )

    import os

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)

    from . import models  # noqa: F401  (registers tables)
    from .cli import register_cli
    from .routes import auth, doctor, patient, pharmacy, records, search

    for module in (auth, patient, doctor, pharmacy, search, records):
        app.register_blueprint(module.bp)
    register_cli(app)

    with app.app_context():
        db.create_all()

    @app.template_filter("dt")
    def format_datetime(value):
        return value.strftime("%d %b %Y, %H:%M UTC") if value else "-"

    @app.context_processor
    def inject_user():
        from .services.authentication import get_current_user

        return {"current_user": get_current_user()}

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    def _error(code, title, message):
        if request.path.startswith("/api/"):
            return jsonify(error=message), code
        return render_template("error.html", code=code, title=title, message=message), code

    @app.errorhandler(400)
    def bad_request(_e):
        return _error(400, "Request rejected", "The request could not be verified. Reload the page and try again.")

    @app.errorhandler(403)
    def forbidden(_e):
        return _error(403, "Access denied", "You do not have permission to do that.")

    @app.errorhandler(404)
    def not_found(_e):
        return _error(404, "Not found", "That page or document could not be found.")

    @app.errorhandler(413)
    def too_large(_e):
        return _error(413, "File too large", f"Uploads can be at most {app.config['MAX_UPLOAD_MB']} MB.")

    return app
