"""Stock Opname (wizard) and Retur Barang."""
from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db
from ..models import (ApprovalHistory, Batch, Department, Item, StockBalance, StockOpname, StockOpnameDetail, StockReturn,
                      StockReturnDetail, Supplier, Warehouse)
from ..permissions import has_perm, require
from ..services import audit
from ..services import stock as S
from ..services.numbering import next_number
from ..utils import paginate, to_date, to_int, today
from . import bp
from .helpers import attempt, form_lines

OPNAME_STEPS = ["Draft", "Menunggu Persetujuan", "Disetujui", "Selesai"]


# ----------------------------------------------------------------- opname
@bp.route("/opname")
@require("opname.view")
def opname():
    a = request.args
    q = StockOpname.query
    if a.get("status"):
        q = q.filter_by(status=a["status"])
    counts = {s: StockOpname.query.filter_by(status=s).count() for s in ["Draft", "Menunggu Persetujuan", "Disetujui", "Ditolak", "Selesai"]}
    page = paginate(q.order_by(StockOpname.id.desc()), a.get("page"), 12)
    return render_template("inventory/opname.html", page=page, args=a, counts=counts)


@bp.route("/opname/new", methods=["GET", "POST"])
@require("opname.manage")
def opname_new():
    whs = Warehouse.query.filter_by(active=True).all()
    wid = to_int(request.values.get("warehouse_id"))
    if request.method == "POST":
        wh = db.session.get(Warehouse, wid)
        ids = request.form.getlist("bal_id")
        if not wh or not ids:
            flash("Pilih lokasi dan minimal satu batch untuk dihitung.", "danger")
            return redirect(url_for("inventory.opname_new", warehouse_id=wid or ""))
        op = StockOpname(number=next_number("SO", StockOpname), warehouse_id=wh.id, counted_by_id=current_user.id, status="Draft",
                         notes=(request.form.get("notes") or "").strip()[:255] or None)
        errors = []
        for bid in ids:
            bal = db.session.get(StockBalance, to_int(bid))
            if not bal or bal.warehouse_id != wh.id:
                continue
            phys_raw = request.form.get(f"physical_{bid}", "")
            if phys_raw.strip() == "":
                errors.append(f"Hasil hitung {bal.item.name} ({bal.batch.batch_no}) belum diisi.")
                continue
            phys = to_int(phys_raw, -1)
            if phys < 0:
                errors.append(f"Hasil hitung {bal.item.name} tidak valid.")
                continue
            seen = to_int(request.form.get(f"system_{bid}"), bal.quantity)
            if seen != bal.quantity:
                errors.append(f"Stok sistem {bal.item.name} ({bal.batch.batch_no}) berubah dari {seen} menjadi {bal.quantity} sejak halaman dibuka. Muat ulang dan hitung kembali.")
                continue
            diff = phys - bal.quantity
            reason = (request.form.get(f"reason_{bid}") or "").strip()[:255]
            if diff != 0 and not reason:
                errors.append(f"Alasan selisih {bal.item.name} ({bal.batch.batch_no}) wajib diisi.")
            op.details.append(StockOpnameDetail(item_id=bal.item_id, batch_id=bal.batch_id, system_qty=bal.quantity, physical_qty=phys,
                                                difference=diff, reason=reason or None))
        if errors:
            for e in dict.fromkeys(errors):
                flash(e, "danger")
            return redirect(url_for("inventory.opname_new", warehouse_id=wid))
        db.session.add(op)
        db.session.flush()
        audit.log("CREATE", "Stock Opname", op.id, op.number, new={"lines": len(op.details), "wh": wh.name})
        db.session.commit()
        if request.form.get("action") == "submit":
            attempt(lambda: S.submit_opname(op, current_user), "Stock opname diajukan untuk persetujuan.")
        else:
            flash(f"Draft stock opname {op.number} disimpan.", "success")
        return redirect(url_for("inventory.opname_detail", opname_id=op.id))
    bals = []
    if wid:
        bals = (StockBalance.query.join(Batch, Batch.id == StockBalance.batch_id).join(Item, Item.id == StockBalance.item_id)
                .filter(StockBalance.warehouse_id == wid, StockBalance.quantity > 0).order_by(Item.name, Batch.expiry_date).all())
    return render_template("inventory/opname_new.html", whs=whs, wid=wid, bals=bals)


@bp.route("/opname/<int:opname_id>")
@require("opname.view")
def opname_detail(opname_id):
    op = db.get_or_404(StockOpname, opname_id)
    moved = S.moved_since_count(op) if op.status in ("Draft", "Menunggu Persetujuan", "Disetujui") else {}
    hist = ApprovalHistory.query.filter_by(entity_type="opname", entity_id=op.id).order_by(ApprovalHistory.created_at, ApprovalHistory.id).all()
    cur = OPNAME_STEPS.index(op.status) if op.status in OPNAME_STEPS else 1
    value_diff = sum(d.difference * float(d.batch.unit_cost) for d in op.details)
    return render_template("inventory/opname_detail.html", op=op, moved=moved, history=hist, steps=OPNAME_STEPS, cur=cur, value_diff=value_diff)


@bp.route("/opname/<int:opname_id>/action", methods=["POST"])
@require("opname.view")
def opname_action(opname_id):
    op = db.get_or_404(StockOpname, opname_id)
    act = request.form.get("action")
    need = {"submit": "opname.manage", "approve": "opname.approve", "reject": "opname.approve", "apply": "opname.approve"}.get(act)
    if not need or not has_perm(current_user, need):
        abort(403)
    if act == "submit":
        attempt(lambda: S.submit_opname(op, current_user), "Diajukan untuk persetujuan Kepala Inventory.")
    elif act == "approve":
        attempt(lambda: S.approve_opname(op, current_user, True, request.form.get("note", "")), "Stock opname disetujui. Penyesuaian belum diposting sampai dikonfirmasi.")
    elif act == "reject":
        attempt(lambda: S.approve_opname(op, current_user, False, request.form.get("note", "")), "Stock opname ditolak; saldo tidak berubah.")
    elif act == "apply":
        attempt(lambda: S.apply_opname(op, current_user), "Penyesuaian stok diposting ke ledger.")
    return redirect(url_for("inventory.opname_detail", opname_id=op.id))


# ----------------------------------------------------------------- returns
@bp.route("/returns")
@require("returns.view")
def stock_returns():
    a = request.args
    q = StockReturn.query
    if a.get("type"):
        q = q.filter_by(type=a["type"])
    if a.get("status"):
        q = q.filter_by(status=a["status"])
    page = paginate(q.order_by(StockReturn.id.desc()), a.get("page"), 12)
    return render_template("inventory/returns.html", page=page, args=a)


@bp.route("/api/batches")
@require("returns.manage", "opname.manage", "expiry.manage")
def api_batches():
    wid, iid = to_int(request.args.get("warehouse_id")), to_int(request.args.get("item_id"))
    rows = StockBalance.query.join(Batch).filter(StockBalance.warehouse_id == wid, StockBalance.item_id == iid, StockBalance.quantity > 0).order_by(Batch.expiry_date).all()
    return jsonify(success=True, batches=[dict(balance_id=b.id, batch_id=b.batch_id, batch_no=b.batch.batch_no, quantity=b.quantity,
                                               available=b.available, quarantined=b.quarantined, expiry=b.batch.expiry_date.isoformat() if b.batch.expiry_date else None,
                                               cls=b.batch.expiry_class()) for b in rows])


@bp.route("/returns/new", methods=["GET", "POST"])
@require("returns.manage")
def return_new():
    ctx = dict(items=Item.query.order_by(Item.name).all(), whs=Warehouse.query.filter_by(active=True).all(), sups=Supplier.query.order_by(Supplier.name).all(),
               depts=Department.query.filter_by(active=True).all(), prefill=request.args)
    if request.method == "POST":
        errors = []
        rtype = request.form.get("type")
        if rtype not in ("Retur ke Supplier", "Retur dari Unit"):
            errors.append("Jenis retur tidak valid.")
        reason = request.form.get("reason_type") if request.form.get("reason_type") in ("Rusak", "Tidak Sesuai", "Kedaluwarsa", "Lainnya") else "Lainnya"
        wid = to_int(request.form.get("warehouse_id"))
        ret = StockReturn(number=next_number("RT", StockReturn), type=rtype or "", reason_type=reason, warehouse_id=wid, status="Draft", user_id=current_user.id,
                          ref_no=(request.form.get("ref_no") or "").strip()[:40] or None, supplier_id=to_int(request.form.get("supplier_id")) or None,
                          department_id=to_int(request.form.get("department_id")) or None, notes=(request.form.get("notes") or "").strip()[:255] or None)
        if rtype == "Retur ke Supplier" and not ret.supplier_id:
            errors.append("Supplier wajib dipilih untuk retur ke supplier.")
        if rtype == "Retur dari Unit" and not ret.department_id:
            errors.append("Unit asal wajib dipilih untuk retur dari unit.")
        if not db.session.get(Warehouse, wid or 0):
            errors.append("Lokasi wajib dipilih.")
        lines = form_lines(request.form, ["item_id", "batch_id", "quantity", "condition"])
        if not lines:
            errors.append("Tambahkan minimal satu barang.")
        for ln in lines:
            item, batch, qty = db.session.get(Item, to_int(ln["item_id"])), db.session.get(Batch, to_int(ln["batch_id"])), to_int(ln["quantity"])
            if not item or not batch or batch.item_id != item.id:
                errors.append("Barang/batch tidak valid.")
                continue
            if qty <= 0:
                errors.append(f"Jumlah retur {item.name} harus lebih dari 0.")
                continue
            ret.details.append(StockReturnDetail(item_id=item.id, batch_id=batch.id, quantity=qty,
                                                 condition=ln["condition"] if ln["condition"] in ("Baik", "Rusak", "Kedaluwarsa") else "Baik", reason=reason))
        if errors:
            for e in dict.fromkeys(errors):
                flash(e, "danger")
            return render_template("inventory/return_form.html", form=request.form, rows=lines, **ctx)
        db.session.add(ret)
        db.session.flush()
        audit.log("CREATE", "Retur Barang", ret.id, ret.number, new={"type": ret.type, "reason": reason})
        db.session.commit()
        if request.form.get("action") == "process":
            attempt(lambda: S.process_return(ret, current_user), "Retur diproses dan stok diperbarui sesuai jenis retur.")
        else:
            flash(f"Draft retur {ret.number} disimpan.", "success")
        return redirect(url_for("inventory.return_detail", return_id=ret.id))
    return render_template("inventory/return_form.html", form={}, rows=[], **ctx)


@bp.route("/returns/<int:return_id>")
@require("returns.view")
def return_detail(return_id):
    r = db.get_or_404(StockReturn, return_id)
    return render_template("inventory/return_detail.html", r=r)


@bp.route("/returns/<int:return_id>/action", methods=["POST"])
@require("returns.manage")
def return_action(return_id):
    r = db.get_or_404(StockReturn, return_id)
    if request.form.get("action") == "process":
        attempt(lambda: S.process_return(r, current_user), "Retur diproses.")
    elif request.form.get("action") == "cancel":
        if r.status != "Draft":
            flash("Hanya draft retur yang dapat dibatalkan.", "danger")
        else:
            r.status = "Dibatalkan"
            audit.log("CANCEL", "Retur Barang", r.id, r.number, old={"status": "Draft"}, new={"status": "Dibatalkan"})
            db.session.commit()
            flash("Draft retur dibatalkan.", "success")
    return redirect(url_for("inventory.return_detail", return_id=r.id))
