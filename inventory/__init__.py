"""MEDVORA - Intelligent Hospital Inventory Management System.

Standalone application:  from inventory import create_app
All routes live under /inventory, the REST API under /api/inventory.
"""
from flask import Flask, redirect, render_template, url_for

from .extensions import csrf, db, login_manager, migrate

__version__ = "1.0.0"


def init_medvora(app):
    """Register MEDVORA extensions & blueprints on an existing Flask app (called by create_app)."""
    app.config.setdefault("HOSPITAL_NAME", "Medvora General Hospital")
    app.config.setdefault("DEMO_MODE", True)
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    from . import models  # noqa: F401  (register tables)
    from .api import api_bp
    from .routes import bp
    app.register_blueprint(bp)
    app.register_blueprint(api_bp)
    return app


@login_manager.user_loader
def load_user(user_id):
    from .models import User
    return db.session.get(User, int(user_id))


def create_app(config_name=None):
    """Application factory.

    `config_name=None` -> read FLASK_ENV; development is used ONLY when FLASK_ENV is not set at all.
    Any unknown/blank name raises ConfigError - it never silently falls back to development.
    """
    from config import resolve_config
    name, cfg = resolve_config(config_name)
    if hasattr(cfg, "validate"):
        cfg.validate()
    app = Flask(__name__, static_folder=None)
    app.config.from_object(cfg)
    init_medvora(app)

    @app.route("/")
    def root():
        return redirect(url_for("inventory.dashboard"))

    from .cli import register_cli
    register_cli(app)

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("inventory/error.html", code=403, title="Akses ditolak",
                               message="Peran Anda tidak memiliki izin untuk membuka halaman atau melakukan aksi ini."), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("inventory/error.html", code=404, title="Halaman tidak ditemukan",
                               message="Alamat yang Anda tuju tidak tersedia."), 404

    @app.errorhandler(500)
    def server_error(e):
        db.session.rollback()
        return render_template("inventory/error.html", code=500, title="Terjadi kesalahan",
                               message="Terjadi kesalahan pada server. Tim teknis telah dicatat."), 500

    return app
