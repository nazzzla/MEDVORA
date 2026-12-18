"""Core stock engine: ledger, FEFO/FIFO allocation and all stock-changing transactions.

Rules enforced here (never in the UI only):
  * stock can never go negative (service checks + DB CHECK constraints)
  * expired / damaged / quarantined stock is never allocated for clinical use
  * every confirmed change writes StockMovement rows (the ledger) + audit log
  * every transaction can only be confirmed once (status guard)
Services never commit; callers (routes / seed / tests) own the DB transaction.
"""
from collections import defaultdict
from datetime import datetime, time

from sqlalchemy import func

from ..extensions import db
from ..models import (Batch, InventoryRequest, Item, PurchaseOrder, StockBalance, StockIssue,
                      StockMovement, StockOpname, StockReceipt, StockReservation, StockReturn,
                      StockTransfer, StockTransferDetail, Warehouse)
from ..utils import now, today
from . import audit
from .numbering import next_number


class StockError(Exception):
    """Business rule violation, message is safe to show to the user (Bahasa Indonesia)."""


# --------------------------------------------------------------------------- helpers
def _when(when):
    if when is None:
        return now()
    if isinstance(when, datetime):
        return when
    return datetime.combine(when, time(9, 0))


def _day(when):
    return _when(when).date()


def get_balance(batch_id, warehouse_id, item_id=None, create=False):
    b = StockBalance.query.filter_by(batch_id=batch_id, warehouse_id=warehouse_id).first()
    if b is None and create:
        b = StockBalance(batch_id=batch_id, warehouse_id=warehouse_id, item_id=item_id,
                         quantity=0, quarantined=0, reserved=0)
        db.session.add(b)
        db.session.flush()
    return b


def item_wh_total(item_id, warehouse_id):
    db.session.flush()
    return db.session.query(func.coalesce(func.sum(StockBalance.quantity), 0)).filter_by(
        item_id=item_id, warehouse_id=warehouse_id).scalar()


def _ledger(mtype, when, ref, item_id, batch, warehouse_id, qty_in=0, qty_out=0, user=None,
            consumption=False, department_id=None, notes=None):
    db.session.flush()
    m = StockMovement(
        movement_date=_when(when), type=mtype, ref_type=ref[0], ref_id=ref[1], ref_no=ref[2],
        item_id=item_id, batch_id=batch.id, warehouse_id=warehouse_id, qty_in=qty_in, qty_out=qty_out,
        balance_after=item_wh_total(item_id, warehouse_id), unit_cost=batch.unit_cost,
        is_consumption=consumption, department_id=department_id,
        user_id=getattr(user, "id", None), notes=notes)
    db.session.add(m)
    return m


def usable_balance_filter(wh_id, item_id, as_of=None):
    d = as_of or today()
    rows = (StockBalance.query.join(Batch, Batch.id == StockBalance.batch_id)
            .filter(StockBalance.warehouse_id == wh_id, StockBalance.item_id == item_id,
                    Batch.condition == "Baik",
                    (Batch.expiry_date.is_(None)) | (Batch.expiry_date > d))
            .all())
    return [r for r in rows if r.quantity - r.quarantined - r.reserved > 0]


def allocation_order(rows, has_expiry):
    """FEFO for items with expiry dates, FIFO otherwise."""
    if has_expiry:
        return sorted(rows, key=lambda r: (r.batch.expiry_date or datetime.max.date(), r.batch.received_date, r.batch_id))
    return sorted(rows, key=lambda r: (r.batch.received_date, r.batch_id))


def available_for_item(item_id, warehouse_id, as_of=None):
    return sum(r.quantity - r.quarantined - r.reserved for r in usable_balance_filter(warehouse_id, item_id, as_of))


def allocate(item, warehouse_id, qty, as_of=None, batch_id=None):
    """Return [(StockBalance, qty)] using FEFO/FIFO; raises StockError when not enough usable stock."""
    if qty <= 0:
        raise StockError(f"Jumlah untuk {item.name} harus lebih dari 0.")
    rows = usable_balance_filter(warehouse_id, item.id, as_of)
    if batch_id:
        rows = [r for r in rows if r.batch_id == int(batch_id)]
    rows = allocation_order(rows, item.has_expiry)
    total = sum(r.quantity - r.quarantined - r.reserved for r in rows)
    if total < qty:
        raise StockError(f"Stok tersedia {item.name} tidak mencukupi (tersedia {total}, diminta {qty}). "
                         "Stok kedaluwarsa, rusak, karantina, atau dialokasikan tidak dapat digunakan.")
    out, need = [], qty
    for r in rows:
        take = min(need, r.quantity - r.quarantined - r.reserved)
        if take > 0:
            out.append((r, take))
            need -= take
        if need == 0:
            break
    return out


def _find_or_create_batch(item, batch_no, expiry, cost, supplier_id, received, condition="Baik"):
    batch = Batch.query.filter_by(item_id=item.id, batch_no=batch_no).first()
    if batch:
        if (batch.expiry_date or None) != (expiry or None):
            raise StockError(f"Nomor batch {batch_no} untuk {item.name} sudah ada dengan tanggal kedaluwarsa berbeda.")
        return batch
    batch = Batch(item_id=item.id, batch_no=batch_no, expiry_date=expiry, unit_cost=cost,
                  supplier_id=supplier_id, received_date=received, condition="Baik")
    db.session.add(batch)
    db.session.flush()
    return batch


# --------------------------------------------------------------------------- goods receipt
def confirm_receipt(receipt, user, when=None, allow_over=False):
    db.session.flush()
    if receipt.status != "Draft":
        raise StockError("Transaksi penerimaan sudah dikonfirmasi atau dibatalkan.")
    if not receipt.details:
        raise StockError("Penerimaan harus memiliki minimal satu barang.")
    day = _day(when) if when else receipt.receipt_date
    wh = db.session.get(Warehouse, receipt.warehouse_id)
    if not wh or not wh.active:
        raise StockError("Lokasi penyimpanan tidak valid.")
    po = db.session.get(PurchaseOrder, receipt.po_id) if receipt.po_id else None
    if po and po.status not in ("Ordered", "Partially Received"):
        raise StockError(f"Purchase order {po.number} berstatus {po.status} dan belum dapat menerima barang.")
    seen = defaultdict(int)
    total = 0
    for d in receipt.details:
        item = d.item
        if d.quantity <= 0:
            raise StockError(f"Jumlah {item.name} harus lebih dari 0.")
        if d.unit_cost is None or d.unit_cost < 0:
            raise StockError(f"Harga satuan {item.name} tidak valid.")
        if not (d.batch_no or "").strip():
            raise StockError(f"Nomor batch {item.name} wajib diisi.")
        if d.condition not in ("Baik", "Rusak"):
            raise StockError(f"Kondisi {item.name} tidak valid.")
        if item.has_expiry:
            if not d.expiry_date:
                raise StockError(f"Tanggal kedaluwarsa {item.name} wajib diisi.")
            if d.expiry_date <= day:
                raise StockError(f"{item.name} batch {d.batch_no} sudah kedaluwarsa dan tidak dapat diterima sebagai stok.")
        elif d.expiry_date:
            d.expiry_date = None
        if po:
            seen[item.id] += d.quantity
    if po:
        pod = {x.item_id: x for x in po.details}
        for item_id, q in seen.items():
            if item_id not in pod:
                raise StockError("Barang tidak terdapat pada purchase order.")
            if q > pod[item_id].remaining and not allow_over:
                raise StockError(f"Jumlah terima {pod[item_id].item.name} ({q}) melebihi sisa pesanan ({pod[item_id].remaining}). "
                                 "Diperlukan penyesuaian oleh Kepala Inventory.")
    for d in receipt.details:
        batch = _find_or_create_batch(d.item, d.batch_no.strip(), d.expiry_date, d.unit_cost,
                                      receipt.supplier_id, day, "Baik")
        d.batch_id = batch.id
        bal = get_balance(batch.id, receipt.warehouse_id, d.item_id, create=True)
        bal.quantity += d.quantity
        if d.condition == "Rusak":
            bal.quarantined += d.quantity
        total += d.quantity * d.unit_cost
        _ledger("RECEIPT", when or datetime.combine(day, time(9, 0)), ("receipt", receipt.id, receipt.number),
                d.item_id, batch, receipt.warehouse_id, qty_in=d.quantity, user=user,
                notes=("Diterima rusak - dikarantina" if d.condition == "Rusak" else None))
    if po:
        for item_id, q in seen.items():
            pod[item_id].received_qty += q
        po.status = "Received" if all(x.received_qty >= x.quantity for x in po.details) else "Partially Received"
        if po.status == "Received":
            po.completed_at = _when(when)
        audit.approval("po", po.id, "receive", None, po.status, f"Penerimaan {receipt.number}", user)
    receipt.status = "Confirmed"
    receipt.total_value = total
    receipt.confirmed_at = _when(when)
    audit.log("CONFIRM", "Barang Masuk", receipt.id, receipt.number, new={"status": "Confirmed", "total": total}, user=user)
    return receipt


def cancel_receipt(receipt, user, reason="", when=None):
    if receipt.status != "Confirmed":
        raise StockError("Hanya penerimaan terkonfirmasi yang dapat dibatalkan.")
    for d in receipt.details:
        bal = get_balance(d.batch_id, receipt.warehouse_id)
        free = (bal.quantity - bal.reserved - (bal.quarantined if d.condition != "Rusak" else 0)) if bal else 0
        if d.condition == "Rusak" and bal:
            free = bal.quantity - bal.reserved
        if not bal or free < d.quantity:
            raise StockError(f"Penerimaan {d.item.name} tidak dapat dibatalkan karena stok sudah digunakan/dialokasikan.")
    for d in receipt.details:
        bal = get_balance(d.batch_id, receipt.warehouse_id)
        bal.quantity -= d.quantity
        if d.condition == "Rusak":
            bal.quarantined = max(0, bal.quarantined - d.quantity)
        _ledger("REVERSAL", when, ("receipt", receipt.id, receipt.number), d.item_id, d.batch,
                receipt.warehouse_id, qty_out=d.quantity, user=user, notes=f"Pembatalan: {reason}"[:250])
    if receipt.po_id:
        po = db.session.get(PurchaseOrder, receipt.po_id)
        pod = {x.item_id: x for x in po.details}
        for d in receipt.details:
            pod[d.item_id].received_qty = max(0, pod[d.item_id].received_qty - d.quantity)
        po.status = "Partially Received" if any(x.received_qty for x in po.details) else "Ordered"
        po.completed_at = None
    receipt.status = "Dibatalkan"
    audit.log("CANCEL", "Barang Masuk", receipt.id, receipt.number, old={"status": "Confirmed"},
              new={"status": "Dibatalkan", "reason": reason}, user=user)


# --------------------------------------------------------------------------- goods issue
def confirm_issue(issue, user, when=None):
    db.session.flush()
    if issue.status != "Draft":
        raise StockError("Transaksi pengeluaran sudah dikonfirmasi atau dibatalkan.")
    if not issue.details:
        raise StockError("Pengeluaran harus memiliki minimal satu barang.")
    day = _day(when) if when else issue.issue_date
    if issue.is_consumption and not issue.department_id:
        raise StockError("Unit tujuan wajib dipilih untuk pemakaian unit.")
    # plan all allocations first so that a failure leaves nothing half-done
    plan, wanted = [], defaultdict(int)
    for d in list(issue.details):
        if d.item.status != "Aktif":
            raise StockError(f"Barang {d.item.name} nonaktif.")
        wanted[(d.item_id, d.batch_id)] += d.quantity
    for (item_id, batch_id), qty in wanted.items():
        item = db.session.get(Item, item_id)
        plan.append((item, allocate(item, issue.warehouse_id, qty, as_of=day, batch_id=batch_id)))
    # check combined demand for the same item across lines with and without explicit batch
    per_item = defaultdict(int)
    for item, allocs in plan:
        per_item[item.id] += sum(q for _, q in allocs)
    for item_id, q in per_item.items():
        if q > available_for_item(item_id, issue.warehouse_id, day):
            raise StockError("Stok tidak mencukupi untuk beberapa baris barang yang sama.")
    issue.details.clear()
    db.session.flush()
    from ..models import StockIssueDetail
    for item, allocs in plan:
        for bal, q in allocs:
            bal.quantity -= q
            issue.details.append(StockIssueDetail(item_id=item.id, batch_id=bal.batch_id, quantity=q,
                                                  unit_cost=bal.batch.unit_cost))
            _ledger("ISSUE", when or datetime.combine(day, time(10, 0)), ("issue", issue.id, issue.number),
                    item.id, bal.batch, issue.warehouse_id, qty_out=q, user=user,
                    consumption=issue.is_consumption, department_id=issue.department_id, notes=issue.purpose)
    issue.status = "Confirmed"
    issue.confirmed_at = _when(when)
    audit.log("CONFIRM", "Barang Keluar", issue.id, issue.number, new={"status": "Confirmed"}, user=user)
    return issue


def cancel_issue(issue, user, reason="", when=None):
    if issue.status != "Confirmed":
        raise StockError("Hanya pengeluaran terkonfirmasi yang dapat dibatalkan.")
    for d in issue.details:
        bal = get_balance(d.batch_id, issue.warehouse_id, d.item_id, create=True)
        bal.quantity += d.quantity
        _ledger("REVERSAL", when, ("issue", issue.id, issue.number), d.item_id, d.batch, issue.warehouse_id,
                qty_in=d.quantity, user=user, consumption=False, notes=f"Pembatalan: {reason}"[:250])
    issue.status = "Dibatalkan"
    audit.log("CANCEL", "Barang Keluar", issue.id, issue.number, old={"status": "Confirmed"},
              new={"status": "Dibatalkan", "reason": reason}, user=user)


# --------------------------------------------------------------------------- transfers
def prepare_transfer(transfer, user, when=None, clamp=False):
    """Draft -> Siap Dikirim: allocate FEFO/FIFO batches and reserve them (no physical movement yet).

    With clamp=True a line gets min(requested, available) (partial fulfilment); lines with 0 are dropped.
    """
    db.session.flush()
    if transfer.status != "Draft":
        raise StockError("Distribusi sudah disiapkan atau diproses.")
    if transfer.source_id == transfer.dest_id:
        raise StockError("Lokasi asal dan tujuan tidak boleh sama.")
    if not transfer.details:
        raise StockError("Distribusi harus memiliki minimal satu barang.")
    day = _day(when) if when else today()
    wanted = defaultdict(int)
    for d in transfer.details:
        wanted[d.item_id] += d.quantity
    plan = []
    for item_id, qty in wanted.items():
        item = db.session.get(Item, item_id)
        avail = available_for_item(item_id, transfer.source_id, day)
        if avail < qty:
            if not clamp:
                raise StockError(f"Stok tersedia {item.name} tidak mencukupi (tersedia {avail}, diminta {qty}).")
            qty = avail
        if qty > 0:
            plan.append((item, allocate(item, transfer.source_id, qty, as_of=day)))
    if not plan:
        raise StockError("Tidak ada stok tersedia untuk memenuhi distribusi ini.")
    transfer.details.clear()
    db.session.flush()
    for item, allocs in plan:
        for bal, q in allocs:
            det = StockTransferDetail(transfer_id=transfer.id, item_id=item.id, batch_id=bal.batch_id, quantity=q)
            db.session.add(det)
            db.session.flush()
            bal.reserved += q
            db.session.add(StockReservation(transfer_id=transfer.id, detail_id=det.id, batch_id=bal.batch_id,
                                            warehouse_id=transfer.source_id, quantity=q, status="Aktif"))
    db.session.flush()
    db.session.expire(transfer, ["details"])
    transfer.status = "Siap Dikirim"
    transfer.ready_at = _when(when)
    audit.log("PREPARE", "Distribusi", transfer.id, transfer.number, new={"status": "Siap Dikirim"}, user=user)
    return transfer


def _release_reservations(transfer, status):
    for r in StockReservation.query.filter_by(transfer_id=transfer.id, status="Aktif").all():
        bal = get_balance(r.batch_id, r.warehouse_id)
        if bal:
            bal.reserved = max(0, bal.reserved - r.quantity)
        r.status = status


def dispatch_transfer(transfer, user, when=None):
    if transfer.status != "Siap Dikirim":
        raise StockError("Distribusi harus berstatus Siap Dikirim untuk dikirim.")
    for r in StockReservation.query.filter_by(transfer_id=transfer.id, status="Aktif").all():
        bal = get_balance(r.batch_id, r.warehouse_id)
        if bal is None or bal.quantity < r.quantity:
            raise StockError("Stok sumber tidak mencukupi saat pengiriman.")
    for d in transfer.details:
        bal = get_balance(d.batch_id, transfer.source_id)
        if bal.quantity < d.quantity:
            raise StockError(f"Stok {d.item.name} di lokasi asal tidak mencukupi.")
        bal.quantity -= d.quantity
        bal.reserved = max(0, bal.reserved - d.quantity)
        _ledger("TRANSFER_OUT", when, ("transfer", transfer.id, transfer.number), d.item_id, d.batch,
                transfer.source_id, qty_out=d.quantity, user=user, notes=f"Dikirim ke {transfer.dest.name}")
    for r in StockReservation.query.filter_by(transfer_id=transfer.id, status="Aktif").all():
        r.status = "Dipakai"
    transfer.status = "Dalam Perjalanan"
    transfer.dispatched_at = _when(when)
    transfer.sender_id = getattr(user, "id", None)
    if transfer.request:
        transfer.request.status = "Dikirim"
    audit.log("DISPATCH", "Distribusi", transfer.id, transfer.number, new={"status": "Dalam Perjalanan"}, user=user)


def receive_transfer(transfer, user, when=None):
    if transfer.status != "Dalam Perjalanan":
        raise StockError("Distribusi belum dikirim atau sudah diterima (konfirmasi ganda ditolak).")
    for d in transfer.details:
        bal = get_balance(d.batch_id, transfer.dest_id, d.item_id, create=True)
        bal.quantity += d.quantity
        _ledger("TRANSFER_IN", when, ("transfer", transfer.id, transfer.number), d.item_id, d.batch,
                transfer.dest_id, qty_in=d.quantity, user=user, notes=f"Diterima dari {transfer.source.name}")
    transfer.status = "Diterima"
    transfer.received_at = _when(when)
    transfer.receiver_id = getattr(user, "id", None)
    req = transfer.request
    if req:
        req.status = "Diterima"
        got = defaultdict(int)
        for d in transfer.details:
            got[d.item_id] += d.quantity
        for rd in req.details:
            rd.fulfilled_qty = got.get(rd.item_id, 0)
    audit.log("RECEIVE", "Distribusi", transfer.id, transfer.number, new={"status": "Diterima"}, user=user)


def cancel_transfer(transfer, user, reason=""):
    if transfer.status not in ("Draft", "Siap Dikirim"):
        raise StockError("Distribusi yang sudah dikirim tidak dapat dibatalkan; lakukan penerimaan atau retur.")
    old = transfer.status
    _release_reservations(transfer, "Dilepas")
    transfer.status = "Dibatalkan"
    if transfer.request and transfer.request.status == "Diproses":
        transfer.request.status = "Disetujui"
    audit.log("CANCEL", "Distribusi", transfer.id, transfer.number, old={"status": old},
              new={"status": "Dibatalkan", "reason": reason}, user=user)


def in_transit_qty(item_id=None):
    q = db.session.query(func.coalesce(func.sum(StockTransferDetail.quantity), 0)).join(
        StockTransfer, StockTransfer.id == StockTransferDetail.transfer_id).filter(
        StockTransfer.status == "Dalam Perjalanan")
    if item_id:
        q = q.filter(StockTransferDetail.item_id == item_id)
    return q.scalar()


# --------------------------------------------------------------------------- inventory requests
def process_request(req, user, source_id, when=None):
    """Disetujui -> Diproses: reserve stock via a prepared transfer (partial fulfilment allowed)."""
    if req.status != "Disetujui":
        raise StockError("Hanya permintaan berstatus Disetujui yang dapat diproses.")
    dest = req.department.warehouse_id
    if not dest:
        raise StockError("Unit peminta belum memiliki lokasi penyimpanan.")
    tr = StockTransfer(number=next_number("DST", StockTransfer, _day(when)), source_id=source_id, dest_id=dest,
                       request_id=req.id, status="Draft", transfer_date=_day(when), notes=f"Permintaan {req.number}")
    db.session.add(tr)
    db.session.flush()
    for d in req.details:
        if d.approved_qty > 0:
            tr.details.append(StockTransferDetail(item_id=d.item_id, quantity=d.approved_qty))
    prepare_transfer(tr, user, when, clamp=True)
    req.status = "Diproses"
    audit.approval("request", req.id, "process", "Disetujui", "Diproses", f"Distribusi {tr.number}", user)
    audit.log("PROCESS", "Permintaan Barang", req.id, req.number, new={"transfer": tr.number}, user=user)
    return tr


# --------------------------------------------------------------------------- stock opname
def submit_opname(op, user):
    if op.status != "Draft":
        raise StockError("Stock opname sudah diajukan.")
    if not op.details:
        raise StockError("Stock opname belum memiliki hasil penghitungan.")
    op.status = "Menunggu Persetujuan"
    audit.approval("opname", op.id, "submit", "Draft", op.status, None, user)
    audit.log("SUBMIT", "Stock Opname", op.id, op.number, new={"status": op.status}, user=user)


def approve_opname(op, user, approve=True, note=""):
    if op.status != "Menunggu Persetujuan":
        raise StockError("Stock opname tidak sedang menunggu persetujuan.")
    op.status = "Disetujui" if approve else "Ditolak"
    op.approved_by_id = getattr(user, "id", None)
    audit.approval("opname", op.id, "approve" if approve else "reject", "Menunggu Persetujuan", op.status, note, user)
    audit.log("APPROVE" if approve else "REJECT", "Stock Opname", op.id, op.number, new={"status": op.status}, user=user)


def apply_opname(op, user, when=None):
    """Post approved variances. Reconciles movements that happened after the count: the variance
    (physical - system snapshot) is applied to the *current* balance, never overwritten."""
    db.session.flush()
    if op.status != "Disetujui" or op.adjusted_at:
        raise StockError("Penyesuaian hanya dapat dilakukan sekali setelah stock opname disetujui.")
    plan = []
    for d in op.details:
        if d.difference == 0:
            continue
        bal = get_balance(d.batch_id, op.warehouse_id, d.item_id, create=True)
        new_qty = bal.quantity + d.difference
        if new_qty < bal.reserved or new_qty < 0:
            raise StockError(f"Penyesuaian {d.item.name} batch {d.batch.batch_no} akan menghasilkan stok negatif/di bawah alokasi.")
        plan.append((d, bal))
    for d, bal in plan:
        bal.quantity += d.difference
        bal.quarantined = min(bal.quarantined, bal.quantity)
        _ledger("OPNAME_ADJ", when, ("opname", op.id, op.number), d.item_id, d.batch, op.warehouse_id,
                qty_in=max(d.difference, 0), qty_out=max(-d.difference, 0), user=user,
                notes=(d.reason or "Penyesuaian stock opname")[:250])
    op.status = "Selesai"
    op.adjusted_at = _when(when)
    audit.log("ADJUST", "Stock Opname", op.id, op.number,
              new={"adjusted_lines": len(plan), "status": "Selesai"}, user=user)


def moved_since_count(op):
    """Detail ids whose balance changed after the count snapshot (for reconciliation warnings)."""
    out = {}
    for d in op.details:
        bal = get_balance(d.batch_id, op.warehouse_id)
        cur = bal.quantity if bal else 0
        if cur != d.system_qty:
            out[d.id] = cur
    return out


# --------------------------------------------------------------------------- returns
def process_return(ret, user, when=None):
    db.session.flush()
    if ret.status != "Draft":
        raise StockError("Retur sudah diproses atau dibatalkan.")
    if not ret.details:
        raise StockError("Retur harus memiliki minimal satu barang.")
    day = _day(when) if when else ret.return_date
    # validate first
    for d in ret.details:
        if d.quantity <= 0:
            raise StockError("Jumlah retur harus lebih dari 0.")
        if ret.type == "Retur ke Supplier":
            bal = get_balance(d.batch_id, ret.warehouse_id)
            if not bal:
                raise StockError(f"Batch {d.batch.batch_no} tidak ada di lokasi retur.")
            if d.condition == "Baik":
                free = max(0, bal.quantity - bal.quarantined - bal.reserved)
            else:
                free = bal.quantity - bal.reserved
            if free < d.quantity:
                raise StockError(f"Stok {d.item.name} batch {d.batch.batch_no} tidak mencukupi untuk diretur (maks {free}).")
    for d in ret.details:
        ref = ("return", ret.id, ret.number)
        if ret.type == "Retur ke Supplier":
            bal = get_balance(d.batch_id, ret.warehouse_id)
            bal.quantity -= d.quantity
            if d.condition != "Baik":
                bal.quarantined = max(0, bal.quarantined - d.quantity)
            _ledger("RETURN_OUT", when, ref, d.item_id, d.batch, ret.warehouse_id, qty_out=d.quantity,
                    user=user, notes=f"Retur {ret.reason_type} ke supplier")
        else:  # Retur dari Unit -> back into the warehouse
            bal = get_balance(d.batch_id, ret.warehouse_id, d.item_id, create=True)
            bal.quantity += d.quantity
            if d.condition != "Baik" or d.batch.is_expired(day):
                bal.quarantined += d.quantity          # damaged / expired never mixes with usable stock
            _ledger("RETURN_IN", when, ref, d.item_id, d.batch, ret.warehouse_id, qty_in=d.quantity,
                    user=user, department_id=ret.department_id, notes=f"Retur {ret.reason_type} dari unit")
    ret.status = "Selesai"
    audit.log("CONFIRM", "Retur Barang", ret.id, ret.number, new={"status": "Selesai"}, user=user)


# --------------------------------------------------------------------------- quarantine / disposal
def quarantine(balance_id, qty, user, note=""):
    bal = db.session.get(StockBalance, balance_id)
    if not bal:
        raise StockError("Data stok tidak ditemukan.")
    free = bal.quantity - bal.quarantined - bal.reserved
    if qty <= 0 or qty > free:
        raise StockError(f"Jumlah karantina tidak valid (maks {free}).")
    bal.quarantined += qty
    audit.log("QUARANTINE", "Batch & Kedaluwarsa", bal.id, bal.batch.batch_no,
              new={"item": bal.item.name, "qty": qty, "note": note}, user=user)


def release_quarantine(balance_id, qty, user):
    bal = db.session.get(StockBalance, balance_id)
    if not bal or qty <= 0 or qty > bal.quarantined:
        raise StockError("Jumlah pelepasan karantina tidak valid.")
    if bal.batch.is_expired() or bal.batch.condition != "Baik":
        raise StockError("Batch kedaluwarsa/rusak tidak dapat dilepas dari karantina.")
    bal.quarantined -= qty
    audit.log("RELEASE_QUARANTINE", "Batch & Kedaluwarsa", bal.id, bal.batch.batch_no,
              new={"item": bal.item.name, "qty": qty}, user=user)


def dispose(balance_id, qty, user, note="", when=None):
    """Authorized disposal: removes expired/quarantined stock from the books (ledger DISPOSAL)."""
    bal = db.session.get(StockBalance, balance_id)
    if not bal:
        raise StockError("Data stok tidak ditemukan.")
    disposable = bal.quantity - bal.reserved if (bal.batch.is_expired() or bal.batch.condition != "Baik") else bal.quarantined
    if qty <= 0 or qty > disposable:
        raise StockError(f"Hanya stok kedaluwarsa/karantina yang dapat dimusnahkan (maks {disposable}).")
    bal.quantity -= qty
    bal.quarantined = min(bal.quarantined, bal.quantity)
    _ledger("DISPOSAL", when, ("disposal", bal.id, bal.batch.batch_no), bal.item_id, bal.batch,
            bal.warehouse_id, qty_out=qty, user=user, notes=(note or "Pemusnahan terotorisasi")[:250])
    audit.log("DISPOSE", "Batch & Kedaluwarsa", bal.id, bal.batch.batch_no,
              new={"item": bal.item.name, "qty": qty, "note": note}, user=user)
