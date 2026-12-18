from datetime import timedelta

from flask import flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import (AuditLog, Batch, InventoryRequest, Item, PurchaseOrder, PurchaseRequest, PurchaseRequestDetail,
                      StockIssue, StockReceipt, StockTransfer, Supplier)
from ..permissions import has_perm, require
from ..services import audit, insights, notifications, summary
from ..services.numbering import next_number
from ..utils import date_range_from_key, fmt_date, today
from . import bp
from .helpers import scope_department


def _greeting():
    from datetime import datetime
    h = datetime.now().hour
    return "Selamat pagi" if h < 11 else "Selamat siang" if h < 15 else "Selamat sore" if h < 18 else "Selamat malam"


@bp.route("/")
@require("dashboard.view")
def dashboard():
    k = summary.dashboard_kpis()
    summ = k["summary"]
    prio = dict(
        critical=sorted([v for v in summ.values() if v["status"] == "Kritis"], key=lambda v: v["A"])[:2],
        out=[v for v in summ.values() if v["status"] == "Habis"][:2],
        near=[r for r in summary.expiry_rows() if r["cls"] == "Peringatan"][:2],
        expired=[r for r in summary.expiry_rows() if r["cls"] == "Kedaluwarsa"][:2],
        late_po=[p for p in PurchaseOrder.query.filter(PurchaseOrder.status.in_(summary.ACTIVE_PO)).all() if p.is_late][:2],
        pending=InventoryRequest.query.filter_by(status="Diajukan").order_by(InventoryRequest.request_date).limit(2).all(),
    )
    activity = (AuditLog.query.filter(~AuditLog.action.in_(["LOGIN", "LOGOUT", "LOGIN_FAILED"]))
                .order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(9).all())
    cards, _, _ = insights.build_insights(limit=3)
    sentence = (f"{k['out']} barang habis, {k['low']} menipis, dan {k['near_expiry']} batch mendekati kedaluwarsa."
                if (k["out"] or k["low"] or k["near_expiry"]) else "Seluruh persediaan dalam kondisi aman.")
    return render_template("inventory/dashboard.html", k=k, prio=prio, activity=activity, top_cards=cards,
                           greeting=_greeting(), sentence=sentence)


@bp.route("/api/charts")
@require("dashboard.view")
def api_charts():
    start, end = date_range_from_key(request.args.get("range", "30d"), request.args.get("start"), request.args.get("end"))
    data = summary.chart_data(start, end)
    data["range"] = dict(start=start.isoformat(), end=end.isoformat())
    return jsonify(success=True, data=data)


@bp.route("/api/search")
@login_required
def api_search():
    q = (request.args.get("q") or "").strip()
    out = []
    if len(q) < 2:
        return jsonify(success=True, results=out)
    like = f"%{q}%"

    def add(group, title, sub, url, icon):
        out.append(dict(group=group, title=title, sub=sub, url=url, icon=icon))
    if has_perm(current_user, "items.view"):
        for it in Item.query.filter((Item.name.ilike(like)) | (Item.code.ilike(like)) | (Item.barcode.ilike(like))).limit(6):
            add("Master Barang", it.name, f"{it.code} · {it.category.name}", url_for("inventory.item_detail", item_id=it.id), "package")
    if has_perm(current_user, "stock.view"):
        for b in Batch.query.filter(Batch.batch_no.ilike(like)).limit(4):
            add("Nomor Batch", f"{b.batch_no} · {b.item.name}", f"Kedaluwarsa {fmt_date(b.expiry_date)}", url_for("inventory.stock_monitor", q=b.batch_no, view="batch"), "barcode")
    if has_perm(current_user, "suppliers.view"):
        for s in Supplier.query.filter((Supplier.name.ilike(like)) | (Supplier.code.ilike(like))).limit(4):
            add("Supplier", s.name, s.code, url_for("inventory.supplier_detail", supplier_id=s.id), "building-2")
    if has_perm(current_user, "po.view"):
        for p in PurchaseOrder.query.filter(PurchaseOrder.number.ilike(like)).limit(4):
            add("Purchase Order", p.number, f"{p.supplier.name} · {p.status}", url_for("inventory.po_detail", po_id=p.id), "shopping-cart")
    if has_perm(current_user, "requests.view"):
        rq = InventoryRequest.query.filter(InventoryRequest.number.ilike(like))
        if scope_department():
            rq = rq.filter_by(department_id=scope_department())
        for r in rq.limit(4):
            add("Permintaan Barang", r.number, f"{r.department.name} · {r.status}", url_for("inventory.request_detail", req_id=r.id), "clipboard-list")
    if has_perm(current_user, "transfers.view"):
        for t in StockTransfer.query.filter(StockTransfer.number.ilike(like)).limit(4):
            add("Distribusi", t.number, f"{t.source.name} → {t.dest.name}", url_for("inventory.transfer_detail", transfer_id=t.id), "truck")
    if has_perm(current_user, "receipts.view"):
        for r in StockReceipt.query.filter(StockReceipt.number.ilike(like)).limit(3):
            add("Transaksi", r.number, f"Barang Masuk · {r.status}", url_for("inventory.receipt_detail", receipt_id=r.id), "package-plus")
    if has_perm(current_user, "issues.view"):
        for r in StockIssue.query.filter(StockIssue.number.ilike(like)).limit(3):
            add("Transaksi", r.number, f"Barang Keluar · {r.status}", url_for("inventory.issue_detail", issue_id=r.id), "package-minus")
    return jsonify(success=True, results=out)


# ---------------------------------------------------------------- notifications
@bp.route("/notifications")
@login_required
def notifications_page():
    status = request.args.get("status", "all")
    prio = request.args.get("priority") or None
    rows = notifications.list_for(current_user, status, prio, limit=200, include_resolved=request.args.get("history") == "1")
    return render_template("inventory/notifications.html", rows=rows, status=status, prio=prio,
                           history=request.args.get("history") == "1")


@bp.route("/api/notifications")
@login_required
def api_notifications():
    rows = notifications.list_for(current_user, "all", limit=12)
    return jsonify(success=True, unread=notifications.unread_count(current_user), items=[
        dict(id=r["n"].id, title=r["n"].title, message=r["n"].message, priority=r["n"].priority, type=r["n"].type,
             link=r["n"].link, read=r["read"], at=fmt_date(r["n"].created_at, True)) for r in rows])


@bp.route("/api/notifications/read", methods=["POST"])
@login_required
def api_notifications_read():
    data = request.get_json(silent=True) or {}
    ids = data.get("ids")
    notifications.mark_read(current_user, None if data.get("all") else [int(i) for i in (ids or [])])
    return jsonify(success=True, unread=notifications.unread_count(current_user))


# ---------------------------------------------------------------- insights
@bp.route("/insights")
@require("insights.view")
def insights_page():
    cards, rows, proc = insights.build_insights()
    health = insights.health_overview(rows)
    counts = {"Tinggi": 0, "Sedang": 0, "Rendah": 0}
    for c in cards:
        counts[c["priority"]] += 1
    risk = sorted([r for r in rows if r["dsr"] is not None and r["P"] > 0], key=lambda r: r["dsr"])[:10]
    fast = sorted([r for r in rows if r["mclass"] == "Fast-moving"], key=lambda r: -r["cons_value"])[:8]
    slow = sorted([r for r in rows if r["mclass"] == "Slow-moving"], key=lambda r: -(r["U"] * float(r["item"].unit_price)))[:8]
    value_total = sum(float(r["item"].unit_price) * r["U"] for r in rows)
    return render_template("inventory/insights.html", cards=cards, rows=rows, proc=proc, health=health, counts=counts,
                           risk=risk, fast=fast, slow=slow, value_total=value_total,
                           window=insights.WINDOW_DAYS, min_tx=insights.MIN_TX, min_days=insights.MIN_DAYS)


@bp.route("/insights", methods=["POST"])
@require("pr.manage")
def insights_create_pr():
    ids = [int(i) for i in request.form.getlist("item_id")]
    if not ids:
        flash("Pilih minimal satu barang untuk dibuatkan purchase request.", "warning")
        return redirect(url_for("inventory.insights_page"))
    _, rows, _ = insights.build_insights()
    by = {r["item"].id: r for r in rows}
    pr = PurchaseRequest(number=next_number("PR", PurchaseRequest), requester_id=current_user.id,
                         reason="Rekomendasi MEDVORA Insights (reorder point)", priority="Normal", status="Draft")
    db.session.add(pr)
    db.session.flush()
    for i in ids:
        r = by.get(i)
        if r and r["rec_qty"] > 0:
            pr.details.append(PurchaseRequestDetail(item_id=i, quantity=r["rec_qty"], est_unit_cost=r["item"].unit_price))
    if not pr.details:
        db.session.rollback()
        flash("Tidak ada rekomendasi kuantitas untuk barang terpilih.", "warning")
        return redirect(url_for("inventory.insights_page"))
    audit.log("CREATE", "Purchase Request", pr.id, pr.number, new={"source": "MEDVORA Insights", "lines": len(pr.details)})
    db.session.commit()
    flash(f"Purchase request {pr.number} dibuat dari rekomendasi Insights.", "success")
    return redirect(url_for("inventory.pr_detail", pr_id=pr.id))
