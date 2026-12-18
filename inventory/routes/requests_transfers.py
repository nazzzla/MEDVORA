"""Permintaan Barang (inventory requests) and Distribusi Antarunit (transfers)."""
from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db
from ..models import (ApprovalHistory, Department, InventoryRequest, InventoryRequestDetail, Item, StockBalance, StockTransfer,
                      StockTransferDetail, Warehouse)
from ..permissions import has_perm, require
from ..services import audit
from ..services import stock as S
from ..services import summary
from ..services import workflow as W
from ..services.numbering import next_number
from ..utils import paginate, to_date, to_int, today
from . import bp
from .helpers import attempt, form_lines, scope_department

REQ_STEPS = ["Draft", "Diajukan", "Disetujui", "Diproses", "Dikirim", "Diterima", "Selesai"]
TR_STEPS = ["Draft", "Siap Dikirim", "Dalam Perjalanan", "Diterima"]


def _own_request_or_403(req):
    sd = scope_department()
    if sd and req.department_id != sd:
        abort(403)


# ----------------------------------------------------------------- requests
@bp.route("/requests")
@require("requests.view")
def requests():
    a = request.args
    q = InventoryRequest.query
    sd = scope_department()
    if sd:
        q = q.filter_by(department_id=sd)
    elif a.get("department"):
        q = q.filter_by(department_id=to_int(a["department"]))
    if a.get("status"):
        q = q.filter_by(status=a["status"])
    if a.get("priority"):
        q = q.filter_by(priority=a["priority"])
    if a.get("q"):
        q = q.filter(InventoryRequest.number.ilike(f"%{a['q'].strip()}%"))
    counts = {s: InventoryRequest.query.filter_by(status=s).filter(*( [InventoryRequest.department_id == sd] if sd else [])).count()
              for s in ["Draft", "Diajukan", "Disetujui", "Ditolak", "Diproses", "Dikirim", "Diterima", "Selesai"]}
    order = db.case({"Urgen": 0, "Tinggi": 1, "Normal": 2, "Rendah": 3}, value=InventoryRequest.priority)
    page = paginate(q.order_by(InventoryRequest.request_date.desc(), InventoryRequest.id.desc()), a.get("page"), 12)
    return render_template("inventory/requests.html", page=page, args=a, counts=counts, depts=Department.query.order_by(Department.name).all())


@bp.route("/requests/new", methods=["GET", "POST"])
@require("requests.create")
def request_new():
    ctx = dict(items=Item.query.filter_by(status="Aktif").order_by(Item.name).all(), depts=Department.query.filter_by(active=True).all())
    if request.method == "POST":
        dept_id = scope_department() or to_int(request.form.get("department_id"))
        errors = []
        if not db.session.get(Department, dept_id or 0):
            errors.append("Unit peminta wajib dipilih.")
        lines = form_lines(request.form, ["item_id", "quantity"])
        if not lines:
            errors.append("Tambahkan minimal satu barang.")
        req = InventoryRequest(number=next_number("REQ", InventoryRequest), department_id=dept_id, requester_id=current_user.id,
                               priority=request.form.get("priority") if request.form.get("priority") in ("Rendah", "Normal", "Tinggi", "Urgen") else "Normal",
                               request_date=today(), needed_date=to_date(request.form.get("needed_date")),
                               notes=(request.form.get("notes") or "").strip()[:255] or None, status="Draft")
        seen = set()
        for ln in lines:
            item = db.session.get(Item, to_int(ln["item_id"]))
            qty = to_int(ln["quantity"])
            if not item or item.status != "Aktif":
                errors.append("Barang tidak valid atau nonaktif.")
                continue
            if qty <= 0:
                errors.append(f"Jumlah {item.name} harus lebih dari 0.")
                continue
            if item.id in seen:
                errors.append(f"{item.name} diinput lebih dari sekali.")
                continue
            seen.add(item.id)
            req.details.append(InventoryRequestDetail(item_id=item.id, requested_qty=qty))
        if req.needed_date and req.needed_date < today():
            errors.append("Tanggal dibutuhkan tidak boleh di masa lalu.")
        if errors:
            for e in dict.fromkeys(errors):
                flash(e, "danger")
            return render_template("inventory/request_form.html", form=request.form, rows=lines, **ctx)
        db.session.add(req)
        db.session.flush()
        audit.log("CREATE", "Permintaan Barang", req.id, req.number, new={"status": "Draft", "dept": req.department.name})
        db.session.commit()
        if request.form.get("action") == "submit":
            attempt(lambda: W.submit_request(req, current_user), f"Permintaan {req.number} diajukan untuk persetujuan.")
        else:
            flash(f"Draft permintaan {req.number} disimpan.", "success")
        return redirect(url_for("inventory.request_detail", req_id=req.id))
    return render_template("inventory/request_form.html", form={}, rows=[], **ctx)


@bp.route("/requests/<int:req_id>")
@require("requests.view")
def request_detail(req_id):
    r = db.get_or_404(InventoryRequest, req_id)
    _own_request_or_403(r)
    tr = next((t for t in sorted(r.transfers, key=lambda t: t.id, reverse=True) if t.status != "Dibatalkan"), None)
    history = ApprovalHistory.query.filter_by(entity_type="request", entity_id=r.id).order_by(ApprovalHistory.created_at, ApprovalHistory.id).all()
    avail = {}
    if r.status in ("Disetujui", "Diajukan"):
        for d in r.details:
            avail[d.item_id] = S.available_for_item(d.item_id, 0) if False else sum(
                S.available_for_item(d.item_id, w.id) for w in Warehouse.query.filter(Warehouse.code.in_(["GP", "GM", "GN", "LAB"])))
    steps = REQ_STEPS if r.status not in ("Ditolak", "Dibatalkan") else ["Draft", "Diajukan", r.status]
    cur = steps.index(r.status) if r.status in steps else 0
    est = None
    if r.status in ("Disetujui", "Diproses", "Dikirim"):
        from datetime import timedelta
        est = r.needed_date or (today() + timedelta(days=2))
    return render_template("inventory/request_detail.html", r=r, tr=tr, history=history, steps=steps, cur=cur, avail=avail, est=est,
                           whs=Warehouse.query.filter_by(active=True).all())


@bp.route("/requests/<int:req_id>/action", methods=["POST"])
@require("requests.view")
def request_action(req_id):
    r = db.get_or_404(InventoryRequest, req_id)
    _own_request_or_403(r)
    act = request.form.get("action")
    need = {"submit": "requests.create", "cancel": "requests.create", "approve": "requests.approve", "reject": "requests.approve",
            "process": "requests.process", "dispatch": "transfers.manage", "complete": "requests.process", "receive": "transfers.receive"}.get(act)
    if not need or not has_perm(current_user, need):
        abort(403)
    tr = next((t for t in sorted(r.transfers, key=lambda t: t.id, reverse=True) if t.status != "Dibatalkan"), None)
    if act == "approve":
        approved = {d.id: to_int(request.form.get(f"approved_{d.id}"), d.requested_qty) for d in r.details}
        attempt(lambda: W.approve_request(r, current_user, approved), f"Permintaan {r.number} disetujui. Stok belum berkurang sampai diproses dan dikirim.")
    elif act == "reject":
        attempt(lambda: W.reject_request(r, current_user, request.form.get("reason", "")), f"Permintaan {r.number} ditolak.")
    elif act == "submit":
        attempt(lambda: W.submit_request(r, current_user), f"Permintaan {r.number} diajukan.")
    elif act == "cancel":
        attempt(lambda: W.cancel_request(r, current_user), "Permintaan dibatalkan.")
    elif act == "process":
        src = to_int(request.form.get("source_id"))
        attempt(lambda: S.process_request(r, current_user, src), "Stok dialokasikan (reservasi) dan distribusi disiapkan.")
    elif act == "dispatch":
        attempt(lambda: S.dispatch_transfer(tr, current_user) if tr else (_ for _ in ()).throw(S.StockError("Distribusi belum disiapkan.")), "Barang dikirim: stok asal berkurang, tercatat dalam perjalanan.")
    elif act == "receive":
        sd = scope_department()
        if sd and tr and tr.dest_id != db.session.get(Department, sd).warehouse_id:
            abort(403)
        attempt(lambda: S.receive_transfer(tr, current_user) if tr else (_ for _ in ()).throw(S.StockError("Tidak ada distribusi untuk diterima.")), "Penerimaan dikonfirmasi: stok unit bertambah.")
    elif act == "complete":
        attempt(lambda: W.complete_request(r, current_user), "Permintaan diselesaikan.")
    return redirect(url_for("inventory.request_detail", req_id=r.id))


# ----------------------------------------------------------------- transfers
@bp.route("/transfers")
@require("transfers.view")
def transfers():
    a = request.args
    q = StockTransfer.query
    sd = scope_department()
    if sd:
        q = q.filter_by(dest_id=db.session.get(Department, sd).warehouse_id)
    if a.get("status"):
        q = q.filter_by(status=a["status"])
    if a.get("q"):
        q = q.filter(StockTransfer.number.ilike(f"%{a['q'].strip()}%"))
    counts = {s: StockTransfer.query.filter_by(status=s).count() for s in TR_STEPS + ["Dibatalkan"]}
    page = paginate(q.order_by(StockTransfer.id.desc()), a.get("page"), 12)
    return render_template("inventory/transfers.html", page=page, args=a, counts=counts)


@bp.route("/transfers/new", methods=["GET", "POST"])
@require("transfers.manage")
def transfer_new():
    ctx = dict(items=Item.query.filter_by(status="Aktif").order_by(Item.name).all(), whs=Warehouse.query.filter_by(active=True).all())
    if request.method == "POST":
        errors = []
        src, dst = to_int(request.form.get("source_id")), to_int(request.form.get("dest_id"))
        if not src or not dst:
            errors.append("Lokasi asal dan tujuan wajib dipilih.")
        elif src == dst:
            errors.append("Lokasi asal dan tujuan tidak boleh sama.")
        lines = form_lines(request.form, ["item_id", "quantity"])
        if not lines:
            errors.append("Tambahkan minimal satu barang.")
        tr = StockTransfer(number=next_number("DST", StockTransfer), source_id=src, dest_id=dst, status="Draft", sender_id=current_user.id,
                           notes=(request.form.get("notes") or "").strip()[:255] or None, transfer_date=today())
        for ln in lines:
            item = db.session.get(Item, to_int(ln["item_id"]))
            qty = to_int(ln["quantity"])
            if not item or qty <= 0:
                errors.append("Barang atau jumlah tidak valid.")
                continue
            tr.details.append(StockTransferDetail(item_id=item.id, quantity=qty))
        if errors:
            for e in dict.fromkeys(errors):
                flash(e, "danger")
            return render_template("inventory/transfer_form.html", form=request.form, rows=lines, **ctx)
        db.session.add(tr)
        db.session.flush()
        audit.log("CREATE", "Distribusi", tr.id, tr.number, new={"status": "Draft"})
        db.session.commit()
        if request.form.get("action") == "ready":
            attempt(lambda: S.prepare_transfer(tr, current_user), "Distribusi disiapkan; stok dialokasikan (reservasi).")
        else:
            flash(f"Draft distribusi {tr.number} disimpan.", "success")
        return redirect(url_for("inventory.transfer_detail", transfer_id=tr.id))
    return render_template("inventory/transfer_form.html", form={}, rows=[], **ctx)


@bp.route("/transfers/<int:transfer_id>")
@require("transfers.view")
def transfer_detail(transfer_id):
    t = db.get_or_404(StockTransfer, transfer_id)
    sd = scope_department()
    if sd and t.dest_id != db.session.get(Department, sd).warehouse_id:
        abort(403)
    steps = TR_STEPS if t.status != "Dibatalkan" else ["Draft", "Dibatalkan"]
    cur = steps.index(t.status) if t.status in steps else 0
    events = [("Dibuat", t.created_at, t.sender.full_name if t.sender else None, "file-plus")]
    if t.ready_at:
        events.append(("Siap dikirim (stok direservasi)", t.ready_at, None, "package-check"))
    if t.dispatched_at:
        events.append(("Dikirim - dalam perjalanan", t.dispatched_at, t.sender.full_name if t.sender else None, "truck"))
    if t.received_at:
        events.append(("Diterima di tujuan", t.received_at, t.receiver.full_name if t.receiver else None, "check-circle-2"))
    return render_template("inventory/transfer_detail.html", t=t, steps=steps, cur=cur, events=events)


@bp.route("/transfers/<int:transfer_id>/action", methods=["POST"])
@require("transfers.view")
def transfer_action(transfer_id):
    t = db.get_or_404(StockTransfer, transfer_id)
    act = request.form.get("action")
    need = {"prepare": "transfers.manage", "dispatch": "transfers.manage", "cancel": "transfers.manage", "receive": "transfers.receive"}.get(act)
    if not need or not has_perm(current_user, need):
        abort(403)
    sd = scope_department()
    if sd and t.dest_id != db.session.get(Department, sd).warehouse_id:
        abort(403)
    fn = {"prepare": lambda: S.prepare_transfer(t, current_user), "dispatch": lambda: S.dispatch_transfer(t, current_user),
          "receive": lambda: S.receive_transfer(t, current_user), "cancel": lambda: S.cancel_transfer(t, current_user, request.form.get("reason", ""))}[act]
    msg = {"prepare": "Distribusi disiapkan; stok direservasi.", "dispatch": "Barang dikirim; stok asal berkurang dan tercatat dalam perjalanan.",
           "receive": "Barang diterima; stok lokasi tujuan bertambah.", "cancel": "Distribusi dibatalkan dan reservasi dilepas."}[act]
    attempt(fn, msg)
    return redirect(url_for("inventory.transfer_detail", transfer_id=t.id))
