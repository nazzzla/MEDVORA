from flask import flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from urllib.parse import urlparse

from ..extensions import db
from ..forms import LoginForm
from ..models import User, UserPreference
from ..permissions import DEMO_ACCOUNTS, DEMO_PASSWORD
from ..services import audit
from ..utils import now
from . import bp
from flask import current_app


def _safe_next(target):
    if not target:
        return None
    p = urlparse(target)
    return target if not p.netloc and not p.scheme and target.startswith("/") and not target.startswith("//") else None


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("inventory.dashboard"))
    form = LoginForm()
    error = None
    if form.validate_on_submit():
        ident = form.identity.data.strip()
        user = User.query.filter((User.username == ident) | (User.email == ident.lower())).first()
        if user and user.active and user.check_password(form.password.data):
            login_user(user, remember=form.remember.data)
            user.last_login = now()
            audit.log("LOGIN", "Autentikasi", user.id, user.username, user=user)
            db.session.commit()
            return redirect(_safe_next(request.args.get("next")) or url_for("inventory.dashboard"))
        audit.log("LOGIN_FAILED", "Autentikasi", None, ident[:60])
        db.session.commit()
        error = "Username/email atau password salah, atau akun tidak aktif."
    elif request.method == "POST":
        error = next(iter(sum(form.errors.values(), [])), "Periksa kembali isian Anda.")
    return render_template("inventory/login.html", form=form, error=error,
                           demo=current_app.config.get("DEMO_MODE") and current_app.config.get("ENV_NAME") != "production",
                           demo_accounts=DEMO_ACCOUNTS, demo_password=DEMO_PASSWORD)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    audit.log("LOGOUT", "Autentikasi", current_user.id, current_user.username)
    db.session.commit()
    logout_user()
    flash("Anda telah keluar dari MEDVORA.", "info")
    return redirect(url_for("inventory.login"))


@bp.route("/preferences/theme", methods=["POST"])
@login_required
def set_theme():
    theme = request.form.get("theme") or (request.get_json(silent=True) or {}).get("theme")
    if theme not in ("light", "dark", "system"):
        return jsonify(success=False), 400
    pref = UserPreference.query.filter_by(user_id=current_user.id, key="theme").first()
    if not pref:
        pref = UserPreference(user_id=current_user.id, key="theme")
        db.session.add(pref)
    pref.value = theme
    db.session.commit()
    return jsonify(success=True, theme=theme)


@bp.route("/preferences/filters", methods=["POST"])
@login_required
def save_filters():
    """Saved table filters (per user, per table)."""
    data = request.get_json(silent=True) or {}
    key = "filters:" + str(data.get("table", ""))[:40]
    pref = UserPreference.query.filter_by(user_id=current_user.id, key=key).first()
    if data.get("clear"):
        if pref:
            db.session.delete(pref)
            db.session.commit()
        return jsonify(success=True, saved=None)
    if not pref:
        pref = UserPreference(user_id=current_user.id, key=key)
        db.session.add(pref)
    pref.value = str(data.get("query", ""))[:500]
    db.session.commit()
    return jsonify(success=True, saved=pref.value)


@bp.route("/profile")
@login_required
def profile():
    from ..permissions import ROLE_PERMS
    perms = ROLE_PERMS.get(current_user.role.key, set())
    return render_template("inventory/profile.html", role_perms=["Akses penuh (semua izin)"] if "*" in perms else sorted(perms))
