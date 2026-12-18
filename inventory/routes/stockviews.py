"""Monitoring Stok and Batch & Kedaluwarsa."""
import calendar
from collections import defaultdict
from datetime import date, timedelta

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db
from ..models import Batch, Category, Item, StockBalance, Supplier, UserPreference, Warehouse
from ..permissions import require
from ..services import stock as S
from ..services import summary
from ..utils import paginate, to_int, today
from . import bp
from .helpers import attempt, scope_department


@bp.route("/stock")
@require("stock.view")
def stock_monitor():
    a = request.args
    wid = to_int(a.get("warehouse_id")) or None
    unit_scope = scope_department()
    if unit_scope:  # Petugas Unit: only their own unit storage
        from ..models import Department
        wid = db.session.get(Department, unit_scope).warehouse_id
    level = a.get("level", "item")
    hosp = summary.stock_summary()
    scope = summary.stock_summary(wid) if wid else hosp
    po_out = summary.outstanding_po_by_item()
    q = (a.get("q") or "").strip().lower()
    rows = []
    if level == "item":
        for iid, s in hosp.items():
            it = s["item"]
            if q and q not in it.name.lower() and q not in it.code.lower() and q not in (it.barcode or ""):
                continue
            if a.get("category") and it.category_id != to_int(a["category"]):
                continue
            if a.get("kind") and it.kind != a["kind"]:
                continue
            if a.get("supplier") and it.supplier_id != to_int(a["supplier"]):
                continue
            if a.get("status") and s["status"] != a["status"]:
                continue
            sc = scope[iid]
            if wid and sc["P"] == 0 and not a.get("status"):
                continue
            rows.append(dict(item=it, s=s, sc=sc, po=po_out.get(iid, 0)))
        rows.sort(key=lambda r: (summary.STATUS_ORDER.index(r["s"]["status"]), r["item"].name))
    else:
        bq = (StockBalance.query.join(Batch, Batch.id == StockBalance.batch_id).join(Item, Item.id == StockBalance.item_id)
              .filter(StockBalance.quantity > 0))
        if wid:
            bq = bq.filter(StockBalance.warehouse_id == wid)
        if q:
            like = f"%{q}%"
            bq = bq.filter((Item.name.ilike(like)) | (Item.code.ilike(like)) | (Batch.batch_no.ilike(like)))
        if a.get("category"):
            bq = bq.filter(Item.category_id == to_int(a["category"]))
        if a.get("kind"):
            bq = bq.filter(Item.kind == a["kind"])
        if a.get("supplier"):
            bq = bq.filter(Item.supplier_id == to_int(a["supplier"]))
        for b in bq.order_by(Item.name, Batch.expiry_date).all():
            cls = b.batch.expiry_class()
            st = "Kedaluwarsa" if cls == "Kedaluwarsa" else ("Karantina" if b.quarantined >= b.quantity or b.batch.condition != "Baik" else hosp[b.item_id]["status"] if b.item_id in hosp else "Aman")
            if a.get("status") and st != a["status"]:
                continue
            rows.append(dict(bal=b, item=b.item, cls=cls, status=st))
    page = paginate(rows, a.get("page"), 18 if a.get("v") == "card" else 16)
    saved = UserPreference.query.filter_by(user_id=current_user.id, key="filters:stock").first()
    return render_template("inventory/stock_monitor.html", page=page, level=level, args=a, view=a.get("v", "table"),
                           cats=Category.query.order_by(Category.name).all(), whs=Warehouse.query.filter_by(active=True).all(),
                           sups=Supplier.query.order_by(Supplier.name).all(), statuses=list(summary.STATUS_META), wid=wid,
                           saved_filter=saved.value if saved else "", counts=summary.status_counts(hosp), locked=bool(unit_scope))


@bp.route("/expiry")
@require("expiry.view")
def expiry():
    a = request.args
    wid = to_int(a.get("warehouse_id")) or None
    cls = a.get("cls") or None
    all_rows = summary.expiry_rows(wid)
    counts = defaultdict(int)
    for r in all_rows:
        counts[r["cls"]] += 1
    rows = [r for r in all_rows if (not cls or r["cls"] == cls)]
    q = (a.get("q") or "").strip().lower()
    if q:
        rows = [r for r in rows if q in r["item"].name.lower() or q in r["batch"].batch_no.lower()]
    # calendar
    try:
        y, m = [int(x) for x in (a.get("month") or today().strftime("%Y-%m")).split("-")]
        first = date(y, m, 1)
    except ValueError:
        first = today().replace(day=1)
    by_day = defaultdict(list)
    for r in all_rows:
        by_day[r["batch"].expiry_date].append(r)
    weeks = calendar.Calendar(firstweekday=0).monthdatescalendar(first.year, first.month)
    prev_m = (first - timedelta(days=1)).replace(day=1)
    next_m = (first + timedelta(days=32)).replace(day=1)
    priority = [r for r in all_rows if r["cls"] in ("Kedaluwarsa", "Peringatan")]
    priority.sort(key=lambda r: r["days"])
    page = paginate(rows, a.get("page"), 14)
    return render_template("inventory/expiry.html", rows=page.items, page=page, args=a, counts=counts, cls=cls,
                           weeks=weeks, by_day=by_day, first=first, prev_m=prev_m.strftime("%Y-%m"), next_m=next_m.strftime("%Y-%m"),
                           priority=priority[:10], whs=Warehouse.query.filter_by(active=True).all(), view=a.get("v", "table"))


@bp.route("/expiry/action", methods=["POST"])
@require("expiry.manage")
def expiry_action():
    from ..permissions import has_perm
    action = request.form.get("action")
    bid = to_int(request.form.get("balance_id"))
    qty = to_int(request.form.get("quantity"))
    note = (request.form.get("note") or "").strip()
    if action == "dispose" and not has_perm(current_user, "expiry.dispose"):
        flash("Pemusnahan hanya dapat diotorisasi oleh Kepala Inventory.", "danger")
        return redirect(request.referrer or url_for("inventory.expiry"))
    fn = {"quarantine": lambda: S.quarantine(bid, qty, current_user, note),
          "release": lambda: S.release_quarantine(bid, qty, current_user),
          "dispose": lambda: S.dispose(bid, qty, current_user, note)}.get(action)
    if not fn:
        flash("Aksi tidak dikenal.", "danger")
    else:
        attempt(fn, {"quarantine": "Stok dipindahkan ke karantina.", "release": "Karantina dilepas.", "dispose": "Pemusnahan tercatat pada ledger."}[action])
    return redirect(request.referrer or url_for("inventory.expiry"))
