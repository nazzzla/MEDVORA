"""Supplier, Purchase Request, Purchase Order, Penerimaan Pengadaan."""
from collections import defaultdict
from datetime import timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from ..extensions import db
from ..models import (ApprovalHistory, Item, PurchaseOrder, PurchaseOrderDetail, PurchaseRequest, PurchaseRequestDetail,
                      StockReceipt, Supplier, SupplierItem)
from ..permissions import has_perm, require
from ..services import audit
from ..services import workflow as W
from ..services.numbering import next_code, next_number
from ..utils import paginate, to_date, to_decimal, to_int, today
from . import bp
from .helpers import attempt, form_lines

PO_COLUMNS = ["Draft", "Pending Approval", "Approved", "Ordered", "Partially Received", "Received", "Cancelled"]


def supplier_stats(s):
    pos = PurchaseOrder.query.filter_by(supplier_id=s.id).all()
    done = [p for p in pos if p.status in ("Received", "Partially Received", "Ordered") and p.ordered_at]
    receipts = [p for p in pos if p.status == "Received" and p.completed_at and p.ordered_at]
    avg_days = (sum((p.completed_at - p.ordered_at).days for p in receipts) / len(receipts)) if receipts else None
    on_time = [p for p in receipts if p.eta_date and p.completed_at.date() <= p.eta_date]
    return dict(total_po=len([p for p in pos if p.status != "Draft"]), value=sum(float(p.total) for p in pos if p.status not in ("Draft", "Cancelled")),
                avg_days=avg_days, on_time_rate=(len(on_time) / len(receipts) * 100) if receipts else None,
                active=[p for p in pos if p.status in ("Pending Approval", "Approved", "Ordered", "Partially Received")], pos=sorted(pos, key=lambda p: p.id, reverse=True)[:12],
                n_received=len(receipts))


# ----------------------------------------------------------------- suppliers
@bp.route("/suppliers")
@require("suppliers.view")
def suppliers():
    q = Supplier.query
    a = request.args
    if a.get("q"):
        like = f"%{a['q'].strip()}%"
        q = q.filter((Supplier.name.ilike(like)) | (Supplier.code.ilike(like)) | (Supplier.contact_person.ilike(like)))
    if a.get("status"):
        q = q.filter_by(status=a["status"])
    rows = [dict(s=s, st=supplier_stats(s)) for s in q.order_by(Supplier.name).all()]
    return render_template("inventory/suppliers.html", rows=rows, args=a)


def _validate_supplier(form, sid=None):
    errs = []
    name = (form.get("name") or "").strip()
    if not name:
        errs.append("Nama perusahaan wajib diisi.")
    email = (form.get("email") or "").strip()
    if email and ("@" not in email or "." not in email.split("@")[-1]):
        errs.append("Format email tidak valid.")
    lt = to_int(form.get("lead_time_days"), 7)
    if lt < 0 or lt > 180:
        errs.append("Lead time harus antara 0 dan 180 hari.")
    dup = Supplier.query.filter(func.lower(Supplier.name) == name.lower())
    if sid:
        dup = dup.filter(Supplier.id != sid)
    if name and dup.first():
        errs.append("Nama supplier sudah terdaftar.")
    return errs


@bp.route("/suppliers/save", methods=["POST"])
@require("suppliers.manage")
def supplier_save():
    sid = to_int(request.form.get("id"))
    errs = _validate_supplier(request.form, sid)
    if errs:
        for e in errs:
            flash(e, "danger")
        return redirect(url_for("inventory.suppliers"))
    s = db.session.get(Supplier, sid) if sid else Supplier(code=next_code("SUP", Supplier, Supplier.code, 3))
    f = request.form
    s.name, s.contact_person, s.phone = f["name"].strip(), (f.get("contact_person") or "").strip(), (f.get("phone") or "").strip()
    s.email, s.address, s.category_note = (f.get("email") or "").strip(), (f.get("address") or "").strip()[:255], (f.get("category_note") or "").strip()[:160]
    s.lead_time_days = to_int(f.get("lead_time_days"), 7)
    s.status = f.get("status") if f.get("status") in ("Aktif", "Nonaktif") else "Aktif"
    if not sid:
        db.session.add(s)
    db.session.flush()
    audit.log("UPDATE" if sid else "CREATE", "Supplier", s.id, s.code, new={"name": s.name, "lead": s.lead_time_days})
    db.session.commit()
    flash("Data supplier disimpan.", "success")
    return redirect(url_for("inventory.suppliers"))


@bp.route("/suppliers/<int:supplier_id>/delete", methods=["POST"])
@require("suppliers.manage")
def supplier_delete(supplier_id):
    s = db.get_or_404(Supplier, supplier_id)
    if PurchaseOrder.query.filter_by(supplier_id=s.id).count() or Item.query.filter_by(supplier_id=s.id).count() or StockReceipt.query.filter_by(supplier_id=s.id).count():
        s.status = "Nonaktif"
        flash("Supplier memiliki riwayat transaksi/barang; status diubah menjadi Nonaktif.", "info")
    else:
        SupplierItem.query.filter_by(supplier_id=s.id).delete()
        audit.log("DELETE", "Supplier", s.id, s.code, old={"name": s.name})
        db.session.delete(s)
        flash("Supplier dihapus.", "success")
    db.session.commit()
    return redirect(url_for("inventory.suppliers"))


@bp.route("/suppliers/<int:supplier_id>")
@require("suppliers.view")
def supplier_detail(supplier_id):
    s = db.get_or_404(Supplier, supplier_id)
    st = supplier_stats(s)
    items = Item.query.filter_by(supplier_id=s.id).order_by(Item.name).all()
    receipts = StockReceipt.query.filter_by(supplier_id=s.id).order_by(StockReceipt.id.desc()).limit(8).all()
    return render_template("inventory/supplier_detail.html", s=s, st=st, items=items, receipts=receipts)


# ----------------------------------------------------------------- purchase requests
@bp.route("/procurement/pr")
@require("pr.view")
def purchase_requests():
    a = request.args
    q = PurchaseRequest.query
    if a.get("status"):
        q = q.filter_by(status=a["status"])
    page = paginate(q.order_by(PurchaseRequest.id.desc()), a.get("page"), 14)
    counts = {s: PurchaseRequest.query.filter_by(status=s).count() for s in ["Draft", "Pending Approval", "Approved", "Rejected", "Converted"]}
    return render_template("inventory/purchase_requests.html", page=page, args=a, counts=counts)


@bp.route("/procurement/pr/new", methods=["GET", "POST"])
@require("pr.manage")
def pr_new():
    items = Item.query.filter_by(status="Aktif").order_by(Item.name).all()
    if request.method == "POST":
        errors = []
        lines = form_lines(request.form, ["item_id", "quantity", "est_unit_cost"])
        if not lines:
            errors.append("Tambahkan minimal satu barang.")
        reason = (request.form.get("reason") or "").strip()
        if not reason:
            errors.append("Alasan pengadaan wajib diisi.")
        pr = PurchaseRequest(number=next_number("PR", PurchaseRequest), requester_id=current_user.id, reason=reason[:255],
                             priority=request.form.get("priority") if request.form.get("priority") in ("Rendah", "Normal", "Tinggi", "Urgen") else "Normal", status="Draft")
        for ln in lines:
            item = db.session.get(Item, to_int(ln["item_id"]))
            qty = to_int(ln["quantity"])
            if not item or qty <= 0:
                errors.append("Barang atau jumlah tidak valid.")
                continue
            pr.details.append(PurchaseRequestDetail(item_id=item.id, quantity=qty, est_unit_cost=to_decimal(ln["est_unit_cost"], item.unit_price)))
        if errors:
            for e in dict.fromkeys(errors):
                flash(e, "danger")
            return render_template("inventory/pr_form.html", items=items, form=request.form, rows=lines)
        db.session.add(pr)
        db.session.flush()
        audit.log("CREATE", "Purchase Request", pr.id, pr.number, new={"lines": len(pr.details)})
        db.session.commit()
        if request.form.get("action") == "submit":
            attempt(lambda: W.submit_pr(pr, current_user), "Purchase request diajukan untuk persetujuan.")
        else:
            flash(f"Draft purchase request {pr.number} disimpan.", "success")
        return redirect(url_for("inventory.pr_detail", pr_id=pr.id))
    return render_template("inventory/pr_form.html", items=items, form={}, rows=[])


@bp.route("/procurement/pr/<int:pr_id>")
@require("pr.view")
def pr_detail(pr_id):
    pr = db.get_or_404(PurchaseRequest, pr_id)
    hist = ApprovalHistory.query.filter_by(entity_type="pr", entity_id=pr.id).order_by(ApprovalHistory.created_at, ApprovalHistory.id).all()
    po = PurchaseOrder.query.filter_by(pr_id=pr.id).first()
    return render_template("inventory/pr_detail.html", pr=pr, history=hist, po=po, sups=Supplier.query.filter_by(status="Aktif").order_by(Supplier.name).all())


@bp.route("/procurement/pr/<int:pr_id>/action", methods=["POST"])
@require("pr.view")
def pr_action(pr_id):
    pr = db.get_or_404(PurchaseRequest, pr_id)
    act = request.form.get("action")
    need = {"submit": "pr.manage", "approve": "pr.approve", "reject": "pr.approve", "convert": "po.manage"}.get(act)
    if not need or not has_perm(current_user, need):
        abort(403)
    if act == "submit":
        attempt(lambda: W.submit_pr(pr, current_user), "Purchase request diajukan.")
    elif act == "approve":
        attempt(lambda: W.approve_pr(pr, current_user), "Purchase request disetujui.")
    elif act == "reject":
        attempt(lambda: W.reject_pr(pr, current_user, request.form.get("reason", "")), "Purchase request ditolak.")
    elif act == "convert":
        sup = db.session.get(Supplier, to_int(request.form.get("supplier_id")))
        if not sup:
            flash("Pilih supplier untuk membuat PO.", "danger")
        else:
            ok, po = attempt(lambda: W.convert_pr_to_po(pr, sup, current_user, eta=to_date(request.form.get("eta"))), "Purchase order Draft dibuat dari purchase request.")
            if ok:
                return redirect(url_for("inventory.po_detail", po_id=po.id))
    return redirect(url_for("inventory.pr_detail", pr_id=pr.id))


# ----------------------------------------------------------------- purchase orders
@bp.route("/procurement/po")
@require("po.view")
def purchase_orders():
    a = request.args
    q = PurchaseOrder.query
    if a.get("supplier"):
        q = q.filter_by(supplier_id=to_int(a["supplier"]))
    if a.get("q"):
        q = q.filter(PurchaseOrder.number.ilike(f"%{a['q'].strip()}%"))
    all_pos = q.order_by(PurchaseOrder.id.desc()).all()
    view = a.get("v", "kanban")
    board = {c: [p for p in all_pos if p.status == c] for c in PO_COLUMNS}
    if view != "kanban" and a.get("status"):
        all_pos = [p for p in all_pos if p.status == a["status"]]
    page = paginate(all_pos, a.get("page"), 14)
    return render_template("inventory/purchase_orders.html", board=board, columns=PO_COLUMNS, page=page, args=a, view=view,
                           sups=Supplier.query.order_by(Supplier.name).all(), limit_done=8)


@bp.route("/procurement/po/new", methods=["GET", "POST"])
@require("po.manage")
def po_new():
    items = Item.query.filter_by(status="Aktif").order_by(Item.name).all()
    sups = Supplier.query.filter_by(status="Aktif").order_by(Supplier.name).all()
    if request.method == "POST":
        errors = []
        sup = db.session.get(Supplier, to_int(request.form.get("supplier_id")))
        if not sup:
            errors.append("Supplier wajib dipilih.")
        lines = form_lines(request.form, ["item_id", "quantity", "unit_price"])
        if not lines:
            errors.append("Tambahkan minimal satu barang.")
        eta = to_date(request.form.get("eta_date"))
        if eta and eta < today():
            errors.append("Estimasi kedatangan tidak boleh di masa lalu.")
        po = PurchaseOrder(number=next_number("PO", PurchaseOrder), supplier_id=sup.id if sup else 0, order_date=today(), status="Draft",
                           eta_date=eta or (today() + timedelta(days=sup.lead_time_days if sup else 7)), created_by_id=current_user.id,
                           notes=(request.form.get("notes") or "").strip()[:255] or None)
        seen = set()
        for ln in lines:
            item = db.session.get(Item, to_int(ln["item_id"]))
            qty = to_int(ln["quantity"])
            if not item or qty <= 0:
                errors.append("Barang atau jumlah tidak valid.")
                continue
            if item.id in seen:
                errors.append(f"{item.name} diinput lebih dari sekali.")
                continue
            seen.add(item.id)
            price = to_decimal(ln["unit_price"], item.unit_price)
            if price < 0:
                errors.append("Harga tidak boleh negatif.")
            po.details.append(PurchaseOrderDetail(item_id=item.id, quantity=qty, unit_price=price))
        if errors:
            for e in dict.fromkeys(errors):
                flash(e, "danger")
            return render_template("inventory/po_form.html", items=items, sups=sups, form=request.form, rows=lines)
        db.session.add(po)
        db.session.flush()
        audit.log("CREATE", "Purchase Order", po.id, po.number, new={"supplier": sup.name, "total": float(po.total)})
        db.session.commit()
        if request.form.get("action") == "submit":
            attempt(lambda: W.submit_po(po, current_user), "Purchase order diajukan untuk persetujuan.")
        else:
            flash(f"Draft purchase order {po.number} disimpan.", "success")
        return redirect(url_for("inventory.po_detail", po_id=po.id))
    return render_template("inventory/po_form.html", items=items, sups=sups, form={}, rows=[])


@bp.route("/procurement/po/<int:po_id>")
@require("po.view")
def po_detail(po_id):
    po = db.get_or_404(PurchaseOrder, po_id)
    hist = ApprovalHistory.query.filter_by(entity_type="po", entity_id=po.id).order_by(ApprovalHistory.created_at, ApprovalHistory.id).all()
    steps = ["Draft", "Pending Approval", "Approved", "Ordered", "Partially Received", "Received"] if po.status != "Cancelled" else ["Draft", "Cancelled"]
    cur = steps.index(po.status) if po.status in steps else 0
    return render_template("inventory/po_detail.html", po=po, history=hist, steps=steps, cur=cur,
                           receipts=StockReceipt.query.filter_by(po_id=po.id).order_by(StockReceipt.id).all())


@bp.route("/procurement/po/<int:po_id>/print")
@require("po.view")
def po_print(po_id):
    po = db.get_or_404(PurchaseOrder, po_id)
    return render_template("inventory/po_print.html", po=po)


@bp.route("/procurement/po/<int:po_id>/action", methods=["POST"])
@require("po.view")
def po_action(po_id):
    po = db.get_or_404(PurchaseOrder, po_id)
    act = request.form.get("action")
    need = {"submit": "po.manage", "order": "po.manage", "cancel": "po.manage", "approve": "po.approve", "update_eta": "po.manage"}.get(act)
    if not need or not has_perm(current_user, need):
        abort(403)
    if act == "submit":
        attempt(lambda: W.submit_po(po, current_user), "PO diajukan untuk persetujuan.")
    elif act == "approve":
        attempt(lambda: W.approve_po(po, current_user), "PO disetujui.")
    elif act == "order":
        attempt(lambda: W.order_po(po, current_user), "PO dikirim ke supplier (status Ordered). Stok baru bertambah setelah barang diterima.")
    elif act == "cancel":
        attempt(lambda: W.cancel_po(po, current_user, request.form.get("reason", "")), "PO dibatalkan.")
    elif act == "update_eta":
        old = po.eta_date
        po.eta_date = to_date(request.form.get("eta_date"), po.eta_date)
        audit.log("UPDATE", "Purchase Order", po.id, po.number, old={"eta": old}, new={"eta": po.eta_date})
        db.session.commit()
        flash("Estimasi kedatangan diperbarui.", "success")
    return redirect(url_for("inventory.po_detail", po_id=po.id))


@bp.route("/procurement/receiving")
@require("po.receive")
def po_receiving():
    pos = PurchaseOrder.query.filter(PurchaseOrder.status.in_(["Ordered", "Partially Received"])).order_by(PurchaseOrder.eta_date).all()
    recent = StockReceipt.query.filter(StockReceipt.po_id.isnot(None)).order_by(StockReceipt.id.desc()).limit(8).all()
    return render_template("inventory/po_receiving.html", pos=pos, recent=recent)
