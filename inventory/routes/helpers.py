"""Shared route helpers: context, filters, form parsing, safe transaction runner."""
from functools import wraps

from flask import current_app, flash, redirect, request, url_for
from flask_login import current_user

from ..extensions import db
from ..navigation import NAV
from ..permissions import has_perm
from ..services import notifications
from ..services.stock import StockError
from ..services.summary import STATUS_META
from ..utils import fmt_date, num, now, rupiah, to_date, to_int, today
from . import bp


def _qs(**over):
    """Current query string with overrides (None removes a key); used for pagination/sort links."""
    from urllib.parse import urlencode
    d = {k: v for k, v in request.args.items() if k != "drawer"}
    for k, v in over.items():
        if v is None or v == "":
            d.pop(k, None)
        else:
            d[k] = v
    return urlencode(d)


@bp.app_context_processor
def inject_globals():
    ctx = dict(qs=_qs, can=lambda p: has_perm(current_user, p), hospital_name=current_app.config.get("HOSPITAL_NAME"),
               demo_mode=current_app.config.get("DEMO_MODE"), STATUS_META=STATUS_META, today_date=today(),
               env_name=current_app.config.get("ENV_NAME", "development"),
               nav_groups=[], unread_count=0, nav_search=[], theme_pref=None)
    if current_user.is_authenticated and request.endpoint and request.endpoint.startswith("inventory."):
        groups = []
        for title, items in NAV:
            vis = []
            for label, endpoint, kw, icon, perm in items:
                if has_perm(current_user, perm):
                    active = request.endpoint == endpoint and (not kw or request.view_args.get("key") == kw.get("key"))
                    extra = {"inventory.items": ["inventory.item_new", "inventory.item_edit", "inventory.item_detail"],
                             "inventory.receipts": ["inventory.receipt_new", "inventory.receipt_detail"],
                             "inventory.issues": ["inventory.issue_new", "inventory.issue_detail"],
                             "inventory.requests": ["inventory.request_new", "inventory.request_detail"],
                             "inventory.transfers": ["inventory.transfer_new", "inventory.transfer_detail"],
                             "inventory.stock_returns": ["inventory.return_new", "inventory.return_detail"],
                             "inventory.opname": ["inventory.opname_new", "inventory.opname_detail"],
                             "inventory.suppliers": ["inventory.supplier_detail"],
                             "inventory.purchase_requests": ["inventory.pr_new", "inventory.pr_detail"],
                             "inventory.purchase_orders": ["inventory.po_new", "inventory.po_detail"],
                             }.get(endpoint, [])
                    if request.endpoint in extra:
                        active = True
                    vis.append(dict(label=label, url=url_for(endpoint, **kw), icon=icon, active=active))
            if vis:
                groups.append(dict(title=title, items=vis, open=any(v["active"] for v in vis)))
        from ..models import UserPreference
        tp = UserPreference.query.filter_by(user_id=current_user.id, key="theme").first()
        ctx["theme_pref"] = tp.value if tp else None
        ctx["nav_groups"] = groups
        if request.endpoint != "inventory.static" and not request.path.startswith("/inventory/api/"):
            notifications.sync()
        ctx["unread_count"] = notifications.unread_count(current_user)
        nav_search = [dict(label=v["label"], url=v["url"], group=g["title"]) for g in groups for v in g["items"]]
        ctx["nav_search"] = nav_search
    return ctx


@bp.app_template_filter("rupiah")
def _rupiah(v, short=False):
    return rupiah(v, short)


@bp.app_template_filter("zip")
def _zip(a, b):
    return list(zip(a, b))


@bp.app_template_filter("num")
def _num(v):
    return num(v)


@bp.app_template_filter("fdate")
def _fdate(v, with_time=False):
    return fmt_date(v, with_time)


@bp.app_template_filter("pct")
def _pct(v):
    return f"{v:+.1f}%".replace(".", ",")


@bp.after_app_request
def security_headers(resp):
    if request.path.startswith("/inventory") or request.path.startswith("/api/inventory"):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if request.path.startswith("/inventory") and request.method == "GET" and not request.path.startswith("/inventory/static"):
            resp.headers.setdefault("Cache-Control", "no-store")
    return resp


def form_lines(form, fields):
    """Zip repeated form fields into row dicts; rows without the first field are dropped."""
    cols = {f: form.getlist(f) for f in fields}
    n = max((len(v) for v in cols.values()), default=0)
    rows = []
    for i in range(n):
        row = {f: (cols[f][i] if i < len(cols[f]) else "") for f in fields}
        if str(row[fields[0]]).strip():
            rows.append(row)
    return rows


def scope_department():
    """Petugas Unit only sees data of their own department."""
    if current_user.is_authenticated and current_user.role.key == "unit":
        return current_user.department_id
    return None


def attempt(fn, ok_message=None, error_redirect=None):
    """Run a stock/workflow action; commit on success, rollback + flash on business-rule failure."""
    try:
        result = fn()
        db.session.commit()
        if ok_message:
            flash(ok_message, "success")
        notifications.force_sync()
        return True, result
    except StockError as e:
        db.session.rollback()
        flash(str(e), "danger")
    except Exception as e:  # defensive: never leave a half-done transaction
        db.session.rollback()
        current_app.logger.exception("Action failed")
        flash("Transaksi gagal diproses dan dibatalkan. Periksa data lalu coba lagi.", "danger")
    return False, None


def back(default="inventory.dashboard", **kw):
    return redirect(request.referrer or url_for(default, **kw))
