"""Manajemen Pengguna, Audit Log, Integration Center, Pengaturan."""
import json
import os
from datetime import datetime, timedelta

from flask import current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import text

from .. import __version__
from ..extensions import db
from ..models import AuditLog, Department, Role, User, UserPreference
from ..permissions import ROLE_DEFS, ROLE_PERMS, require
from ..services import audit, notifications
from ..utils import now, paginate, to_date, to_int, today
from . import bp
from .helpers import attempt


# ----------------------------------------------------------------- users
@bp.route("/users")
@require("users.manage")
def users():
    q = User.query
    a = request.args
    if a.get("q"):
        like = f"%{a['q'].strip()}%"
        q = q.filter((User.username.ilike(like)) | (User.full_name.ilike(like)) | (User.email.ilike(like)))
    return render_template("inventory/users.html", users=q.order_by(User.id).all(), roles=Role.query.all(),
                           depts=Department.query.all(), args=a, role_perms=ROLE_PERMS)


@bp.route("/users/save", methods=["POST"])
@require("users.manage")
def user_save():
    f = request.form
    uid = to_int(f.get("id"))
    username, email, full = (f.get("username") or "").strip().lower(), (f.get("email") or "").strip().lower(), (f.get("full_name") or "").strip()
    pw = f.get("password") or ""
    errs = []
    if not (username and email and full):
        errs.append("Username, email, dan nama lengkap wajib diisi.")
    if "@" not in email:
        errs.append("Format email tidak valid.")
    role = db.session.get(Role, to_int(f.get("role_id")))
    if not role:
        errs.append("Peran wajib dipilih.")
    if (not uid and len(pw) < 8) or (uid and pw and len(pw) < 8):
        errs.append("Password minimal 8 karakter.")
    dup = User.query.filter((User.username == username) | (User.email == email))
    if uid:
        dup = dup.filter(User.id != uid)
    if dup.first():
        errs.append("Username atau email sudah digunakan.")
    if errs:
        for e in errs:
            flash(e, "danger")
        return redirect(url_for("inventory.users"))
    u = db.session.get(User, uid) if uid else User()
    old = dict(role=u.role.key, active=u.active) if uid else None
    u.username, u.email, u.full_name, u.role_id = username, email, full, role.id
    u.department_id = to_int(f.get("department_id")) or None
    if uid and uid == current_user.id and f.get("active") != "on":
        flash("Anda tidak dapat menonaktifkan akun sendiri.", "danger")
        return redirect(url_for("inventory.users"))
    u.active = f.get("active", "on") == "on" if uid else True
    if pw:
        u.set_password(pw)
    if not uid:
        db.session.add(u)
    db.session.flush()
    audit.log("UPDATE" if uid else "CREATE", "Manajemen Pengguna", u.id, u.username, old=old, new=dict(role=role.key, active=u.active, password_changed=bool(pw)))
    db.session.commit()
    flash("Pengguna disimpan.", "success")
    return redirect(url_for("inventory.users"))


# ----------------------------------------------------------------- audit
@bp.route("/audit")
@require("audit.view")
def audit_log():
    a = request.args
    q = AuditLog.query
    if a.get("module"):
        q = q.filter_by(module=a["module"])
    if a.get("action"):
        q = q.filter_by(action=a["action"])
    if a.get("user"):
        q = q.filter(AuditLog.username.ilike(f"%{a['user'].strip()}%"))
    if a.get("q"):
        q = q.filter(AuditLog.ref_no.ilike(f"%{a['q'].strip()}%"))
    s, e = to_date(a.get("start")), to_date(a.get("end"))
    if s:
        q = q.filter(AuditLog.created_at >= datetime.combine(s, datetime.min.time()))
    if e:
        q = q.filter(AuditLog.created_at <= datetime.combine(e, datetime.max.time()))
    page = paginate(q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()), a.get("page"), 20)
    modules = [m for (m,) in db.session.query(AuditLog.module).distinct().order_by(AuditLog.module)]
    actions = [m for (m,) in db.session.query(AuditLog.action).distinct().order_by(AuditLog.action)]
    return render_template("inventory/audit.html", page=page, args=a, modules=modules, actions=actions)


# ----------------------------------------------------------------- integration
def _pref(key, user_id=0):
    p = UserPreference.query.filter_by(user_id=user_id or current_user.id, key=key).first()
    return p.value if p else None


def _set_pref(key, value):
    p = UserPreference.query.filter_by(user_id=current_user.id, key=key).first()
    if not p:
        p = UserPreference(user_id=current_user.id, key=key)
        db.session.add(p)
    p.value = value
    db.session.commit()


ENDPOINTS = [
    ("GET", "/api/inventory/health", "Tidak (publik)", "Status modul dan koneksi database.", "-"),
    ("GET", "/api/inventory/summary", "Sesi / API key", "Ringkasan KPI persediaan.", "-"),
    ("GET", "/api/inventory/items", "Sesi / API key", "Daftar barang + status stok.", "q, category_id, status, page, per_page"),
    ("GET", "/api/inventory/items/{id}", "Sesi / API key", "Detail barang dan batch.", "id (path)"),
    ("GET", "/api/inventory/categories", "Sesi / API key", "Daftar kategori.", "-"),
    ("GET", "/api/inventory/warehouses", "Sesi / API key", "Lokasi penyimpanan dan nilai.", "-"),
    ("GET", "/api/inventory/stock", "Sesi / API key", "Saldo stok per barang.", "warehouse_id, item_id, status"),
    ("GET", "/api/inventory/alerts", "Sesi / API key", "Peringatan dari MEDVORA Insights.", "-"),
    ("GET", "/api/inventory/requests", "Sesi / API key", "Daftar permintaan barang.", "status, department_id, page, per_page"),
    ("POST", "/api/inventory/requests", "Sesi + CSRF / API key", "Buat permintaan barang.", "JSON: department_code, priority, notes, submit, items[]"),
]


@bp.route("/integration")
@require("integration.view")
def integration():
    try:
        db.session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # pragma: no cover
        db_ok = False
    return render_template("inventory/integration.html", db_ok=db_ok, endpoints=ENDPOINTS, version=__version__,
                           last_test=_pref("integration_last_test"), 
                           db_url=current_app.config["SQLALCHEMY_DATABASE_URI"].split("///")[0] + "///…" if "sqlite" in current_app.config["SQLALCHEMY_DATABASE_URI"] else current_app.config["SQLALCHEMY_DATABASE_URI"].split("@")[-1],
                           api_key_set=bool(os.environ.get("MEDVORA_API_KEY")))


@bp.route("/integration/record-test", methods=["POST"])
@require("integration.view")
def integration_record_test():
    """Called by the UI after a successful in-browser test of /api/inventory/health."""
    _set_pref("integration_last_test", now().isoformat(timespec="seconds"))
    return jsonify(success=True)


# ----------------------------------------------------------------- settings
@bp.route("/settings")
@require("settings.manage")
def settings():
    from ..services.insights import DEFAULT_LEAD_TIME, MIN_DAYS, MIN_TX, WINDOW_DAYS
    return render_template("inventory/settings.html", cfg=current_app.config, version=__version__, window=WINDOW_DAYS, min_tx=MIN_TX,
                           min_days=MIN_DAYS, lead=DEFAULT_LEAD_TIME, roles=ROLE_DEFS, role_perms=ROLE_PERMS)


@bp.route("/settings/action", methods=["POST"])
@require("settings.manage")
def settings_action():
    act = request.form.get("action")
    if act == "sync":
        notifications.force_sync()
        flash("Notifikasi dihitung ulang dari kondisi database.", "success")
    elif act == "reset_demo":
        if not current_app.config.get("DEMO_MODE") or current_app.config.get("ENV_NAME") == "production":
            flash("Reset data demo hanya tersedia pada mode pengembangan/demo.", "danger")
        else:
            import sys
            sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
            from seed import run_seed
            run_seed(force=True)
            flash("Data demo direset. Silakan login kembali.", "success")
            from flask_login import logout_user
            logout_user()
            return redirect(url_for("inventory.login"))
    return redirect(url_for("inventory.settings"))
