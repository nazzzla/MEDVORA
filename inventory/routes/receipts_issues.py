"""Barang Masuk (goods receipt) and Barang Keluar (goods issue)."""
from datetime import timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db
from ..models import (Batch, Department, Item, PurchaseOrder, StockBalance, StockIssue, StockIssueDetail, StockReceipt,
                      StockReceiptDetail, Supplier, Warehouse)
from ..permissions import has_perm, require
from ..services import audit
from ..services import stock as S
from ..services.numbering import next_number
from ..utils import paginate, to_date, to_decimal, to_int, today
from . import bp
from .helpers import attempt, form_lines

PURPOSES = {"Pemakaian Unit": True, "Pemakaian Operasional": True, "Bantuan RS Jejaring": False, "Sampel/Uji Mutu": False}


# ----------------------------------------------------------------- receipts
@bp.route("/receipts")
@require("receipts.view")
def receipts():
    a = request.args
    q = StockReceipt.query
    if a.get("status"):
        q = q.filter_by(status=a["status"])
    if a.get("supplier"):
        q = q.filter_by(supplier_id=to_int(a["supplier"]))
    if a.get("q"):
        q = q.filter(StockReceipt.number.ilike(f"%{a['q'].strip()}%"))
    page = paginate(q.order_by(StockReceipt.receipt_date.desc(), StockReceipt.id.desc()), a.get("page"), 14)
    return render_template("inventory/receipts.html", page=page, args=a, sups=Supplier.query.order_by(Supplier.name).all())


def _read_receipt_form(r):
    errors = []
    r.receipt_date = to_date(request.form.get("receipt_date"), today())
    if r.receipt_date > today():
        errors.append("Tanggal penerimaan tidak boleh di masa depan.")
    r.supplier_id = to_int(request.form.get("supplier_id")) or None
    r.po_id = to_int(request.form.get("po_id")) or None
    r.warehouse_id = to_int(request.form.get("warehouse_id"))
    r.delivery_note = (request.form.get("delivery_note") or "").strip()[:60] or None
    r.notes = (request.form.get("notes") or "").strip()[:255] or None
    r.received_by_id = current_user.id
    if not db.session.get(Warehouse, r.warehouse_id or 0):
        errors.append("Lokasi penyimpanan wajib dipilih.")
    r.details.clear()
    lines = form_lines(request.form, ["item_id", "batch_no", "quantity", "unit_cost", "expiry_date", "condition"])
    if not lines:
        errors.append("Tambahkan minimal satu barang.")
    for ln in lines:
        item = db.session.get(Item, to_int(ln["item_id"]))
        qty = to_int(ln["quantity"])
        if not item:
            errors.append("Barang tidak valid.")
            continue
        if qty <= 0:
            errors.append(f"Jumlah {item.name} harus lebih dari 0.")
        if not ln["batch_no"].strip():
            errors.append(f"Nomor batch {item.name} wajib diisi.")
        exp = to_date(ln["expiry_date"])
        if item.has_expiry and not exp:
            errors.append(f"Tanggal kedaluwarsa {item.name} wajib diisi.")
        if item.has_expiry and exp and exp <= r.receipt_date:
            errors.append(f"{item.name}: tanggal kedaluwarsa harus setelah tanggal penerimaan.")
        r.details.append(StockReceiptDetail(item_id=item.id, batch_no=ln["batch_no"].strip()[:60], quantity=max(qty, 1),
                                            unit_cost=to_decimal(ln["unit_cost"]), expiry_date=exp if item.has_expiry else None,
                                            condition=ln["condition"] if ln["condition"] in ("Baik", "Rusak") else "Baik"))
    return errors


@bp.route("/receipts/new", methods=["GET", "POST"])
@require("receipts.manage", "po.receive")
def receipt_new():
    po = db.session.get(PurchaseOrder, to_int(request.args.get("po_id"))) if request.args.get("po_id") else None
    if request.method == "POST":
        r = StockReceipt(number=next_number("GR", StockReceipt), status="Draft")
        errors = _read_receipt_form(r)
        if errors:
            for e in dict.fromkeys(errors):
                flash(e, "danger")
            po = db.session.get(PurchaseOrder, to_int(request.form.get("po_id"))) if request.form.get("po_id") else None
            return render_template("inventory/receipt_form.html", po=po, **_receipt_ctx(), prefill=_prefill_from_form())
        db.session.add(r)
        db.session.flush()
        audit.log("CREATE", "Barang Masuk", r.id, r.number, new={"status": "Draft"})
        db.session.commit()
        if request.form.get("action") == "confirm":
            attempt(lambda: S.confirm_receipt(r, current_user, allow_over=request.form.get("allow_over") == "1" and has_perm(current_user, "po.approve")),
                    f"Penerimaan {r.number} dikonfirmasi. Stok, batch, dan ledger diperbarui.")
            return redirect(url_for("inventory.receipt_detail", receipt_id=r.id))
        db.session.commit()
        flash(f"Draft penerimaan {r.number} disimpan.", "success")
        return redirect(url_for("inventory.receipt_detail", receipt_id=r.id))
    return render_template("inventory/receipt_form.html", po=po, **_receipt_ctx(po), prefill=None)


def _prefill_from_form():
    rows = form_lines(request.form, ["item_id", "batch_no", "quantity", "unit_cost", "expiry_date", "condition"])
    return dict(rows=rows, form=request.form)


def _receipt_ctx(po=None):
    pos = PurchaseOrder.query.filter(PurchaseOrder.status.in_(["Ordered", "Partially Received"])).order_by(PurchaseOrder.number).all()
    return dict(items=Item.query.filter_by(status="Aktif").order_by(Item.name).all(), sups=Supplier.query.filter_by(status="Aktif").order_by(Supplier.name).all(),
                whs=Warehouse.query.filter_by(active=True).all(), pos=pos, today_date=today())


@bp.route("/receipts/<int:receipt_id>")
@require("receipts.view")
def receipt_detail(receipt_id):
    r = db.get_or_404(StockReceipt, receipt_id)
    return render_template("inventory/receipt_detail.html", r=r)


@bp.route("/receipts/<int:receipt_id>/confirm", methods=["POST"])
@require("receipts.manage", "po.receive")
def receipt_confirm(receipt_id):
    r = db.get_or_404(StockReceipt, receipt_id)
    attempt(lambda: S.confirm_receipt(r, current_user, allow_over=request.form.get("allow_over") == "1" and has_perm(current_user, "po.approve")),
            f"Penerimaan {r.number} dikonfirmasi.")
    return redirect(url_for("inventory.receipt_detail", receipt_id=r.id))


@bp.route("/receipts/<int:receipt_id>/cancel", methods=["POST"])
@require("transactions.cancel")
def receipt_cancel(receipt_id):
    r = db.get_or_404(StockReceipt, receipt_id)
    if r.status == "Draft":
        r.status = "Dibatalkan"
        audit.log("CANCEL", "Barang Masuk", r.id, r.number, old={"status": "Draft"}, new={"status": "Dibatalkan"})
        db.session.commit()
        flash("Draft penerimaan dibatalkan.", "success")
    else:
        attempt(lambda: S.cancel_receipt(r, current_user, request.form.get("reason", "")), "Penerimaan dibatalkan dengan jurnal pembalik pada ledger.")
    return redirect(url_for("inventory.receipt_detail", receipt_id=r.id))


# ----------------------------------------------------------------- issues
@bp.route("/issues")
@require("issues.view")
def issues():
    a = request.args
    q = StockIssue.query
    if a.get("status"):
        q = q.filter_by(status=a["status"])
    if a.get("department"):
        q = q.filter_by(department_id=to_int(a["department"]))
    if a.get("q"):
        q = q.filter(StockIssue.number.ilike(f"%{a['q'].strip()}%"))
    page = paginate(q.order_by(StockIssue.issue_date.desc(), StockIssue.id.desc()), a.get("page"), 14)
    return render_template("inventory/issues.html", page=page, args=a, depts=Department.query.order_by(Department.name).all())


@bp.route("/issues/new", methods=["GET", "POST"])
@require("issues.manage")
def issue_new():
    ctx = dict(items=Item.query.filter_by(status="Aktif").order_by(Item.name).all(), whs=Warehouse.query.filter_by(active=True).all(),
               depts=Department.query.filter_by(active=True).all(), purposes=list(PURPOSES))
    if request.method == "POST":
        issue = StockIssue(number=next_number("GI", StockIssue), status="Draft")
        errors = []
        issue.issue_date = to_date(request.form.get("issue_date"), today())
        issue.warehouse_id = to_int(request.form.get("warehouse_id"))
        issue.purpose = request.form.get("purpose") if request.form.get("purpose") in PURPOSES else "Pemakaian Unit"
        issue.is_consumption = PURPOSES[issue.purpose]
        issue.department_id = to_int(request.form.get("department_id")) or None
        issue.notes = (request.form.get("notes") or "").strip()[:255] or None
        issue.issued_by_id = current_user.id
        if issue.issue_date > today():
            errors.append("Tanggal pengeluaran tidak boleh di masa depan.")
        if not db.session.get(Warehouse, issue.warehouse_id or 0):
            errors.append("Lokasi asal wajib dipilih.")
        if issue.is_consumption and not issue.department_id:
            errors.append("Unit tujuan wajib dipilih untuk pemakaian unit.")
        lines = form_lines(request.form, ["item_id", "quantity"])
        if not lines:
            errors.append("Tambahkan minimal satu barang.")
        seen = set()
        for ln in lines:
            item = db.session.get(Item, to_int(ln["item_id"]))
            qty = to_int(ln["quantity"])
            if not item:
                continue
            if item.id in seen:
                errors.append(f"{item.name} diinput lebih dari satu kali; gabungkan jumlahnya.")
            seen.add(item.id)
            if qty <= 0:
                errors.append(f"Jumlah {item.name} harus lebih dari 0.")
                continue
            issue.details.append(StockIssueDetail(item_id=item.id, quantity=qty))
        if errors:
            for e in dict.fromkeys(errors):
                flash(e, "danger")
            return render_template("inventory/issue_form.html", form=request.form, rows=lines, **ctx)
        db.session.add(issue)
        db.session.flush()
        audit.log("CREATE", "Barang Keluar", issue.id, issue.number, new={"status": "Draft"})
        db.session.commit()
        if request.form.get("action") == "confirm":
            attempt(lambda: S.confirm_issue(issue, current_user), f"Pengeluaran {issue.number} dikonfirmasi; batch dialokasikan otomatis (FEFO/FIFO).")
            return redirect(url_for("inventory.issue_detail", issue_id=issue.id))
        db.session.commit()
        flash(f"Draft pengeluaran {issue.number} disimpan.", "success")
        return redirect(url_for("inventory.issue_detail", issue_id=issue.id))
    return render_template("inventory/issue_form.html", form={}, rows=[], **ctx)


@bp.route("/issues/<int:issue_id>")
@require("issues.view")
def issue_detail(issue_id):
    i = db.get_or_404(StockIssue, issue_id)
    return render_template("inventory/issue_detail.html", i=i)


@bp.route("/issues/<int:issue_id>/confirm", methods=["POST"])
@require("issues.manage")
def issue_confirm(issue_id):
    i = db.get_or_404(StockIssue, issue_id)
    attempt(lambda: S.confirm_issue(i, current_user), f"Pengeluaran {i.number} dikonfirmasi.")
    return redirect(url_for("inventory.issue_detail", issue_id=i.id))


@bp.route("/issues/<int:issue_id>/cancel", methods=["POST"])
@require("transactions.cancel")
def issue_cancel(issue_id):
    i = db.get_or_404(StockIssue, issue_id)
    if i.status == "Draft":
        i.status = "Dibatalkan"
        audit.log("CANCEL", "Barang Keluar", i.id, i.number, old={"status": "Draft"}, new={"status": "Dibatalkan"})
        db.session.commit()
        flash("Draft pengeluaran dibatalkan.", "success")
    else:
        attempt(lambda: S.cancel_issue(i, current_user, request.form.get("reason", "")), "Pengeluaran dibatalkan; stok dikembalikan lewat jurnal pembalik.")
    return redirect(url_for("inventory.issue_detail", issue_id=i.id))


@bp.route("/api/stock-availability")
@require("issues.manage", "transfers.manage", "opname.manage", "returns.manage", "requests.process")
def api_availability():
    """Used by forms to show available stock for item + warehouse (live validation hint)."""
    from flask import jsonify
    item_id, wid = to_int(request.args.get("item_id")), to_int(request.args.get("warehouse_id"))
    return jsonify(success=True, available=S.available_for_item(item_id, wid) if item_id and wid else 0)
