"""Approval workflows: inventory requests, purchase requests, purchase orders."""
from datetime import timedelta

from ..extensions import db
from ..models import PurchaseOrder, PurchaseOrderDetail, PurchaseRequest
from ..utils import now, today
from . import audit
from .numbering import next_number
from .stock import StockError, _day, _when


def _move(entity, kind, new_status, action, user, note=None):
    old = entity.status
    entity.status = new_status
    audit.approval(kind, entity.id, action, old, new_status, note, user)
    return old


# ----------------------------------------------------------------- inventory request
def submit_request(req, user, when=None):
    if req.status != "Draft":
        raise StockError("Hanya permintaan Draft yang dapat diajukan.")
    if not req.details:
        raise StockError("Permintaan harus memiliki minimal satu barang.")
    _move(req, "request", "Diajukan", "submit", user)
    audit.log("SUBMIT", "Permintaan Barang", req.id, req.number, new={"status": "Diajukan"}, user=user)


def approve_request(req, user, approved=None, when=None):
    """Approval only changes status/approved qty. It never deducts or reserves stock."""
    db.session.flush()
    if req.status != "Diajukan":
        raise StockError("Permintaan tidak sedang menunggu persetujuan.")
    approved = approved or {}
    total = 0
    for d in req.details:
        q = approved.get(d.id, d.requested_qty)
        if q < 0 or q > d.requested_qty:
            raise StockError(f"Jumlah disetujui {d.item.name} harus antara 0 dan {d.requested_qty}.")
        d.approved_qty = q
        total += q
    if total == 0:
        raise StockError("Minimal satu barang harus disetujui; gunakan Tolak jika seluruhnya ditolak.")
    req.approved_by_id = getattr(user, "id", None)
    req.approved_at = _when(when)
    _move(req, "request", "Disetujui", "approve", user)
    audit.log("APPROVE", "Permintaan Barang", req.id, req.number, new={"status": "Disetujui", "qty": total}, user=user)


def reject_request(req, user, reason, when=None):
    if req.status != "Diajukan":
        raise StockError("Permintaan tidak sedang menunggu persetujuan.")
    if not (reason or "").strip():
        raise StockError("Alasan penolakan wajib diisi.")
    req.rejection_reason = reason.strip()
    req.approved_by_id = getattr(user, "id", None)
    req.approved_at = _when(when)
    _move(req, "request", "Ditolak", "reject", user, reason)
    audit.log("REJECT", "Permintaan Barang", req.id, req.number, new={"status": "Ditolak", "reason": reason}, user=user)


def complete_request(req, user):
    if req.status != "Diterima":
        raise StockError("Permintaan baru dapat diselesaikan setelah barang diterima unit.")
    _move(req, "request", "Selesai", "complete", user)
    audit.log("COMPLETE", "Permintaan Barang", req.id, req.number, new={"status": "Selesai"}, user=user)


def cancel_request(req, user):
    if req.status not in ("Draft", "Diajukan"):
        raise StockError("Permintaan hanya dapat dibatalkan saat Draft/Diajukan.")
    _move(req, "request", "Dibatalkan", "cancel", user)
    audit.log("CANCEL", "Permintaan Barang", req.id, req.number, new={"status": "Dibatalkan"}, user=user)


# ----------------------------------------------------------------- purchase request
def submit_pr(pr, user):
    if pr.status != "Draft":
        raise StockError("Hanya purchase request Draft yang dapat diajukan.")
    if not pr.details:
        raise StockError("Purchase request harus memiliki minimal satu barang.")
    _move(pr, "pr", "Pending Approval", "submit", user)
    audit.log("SUBMIT", "Purchase Request", pr.id, pr.number, new={"status": pr.status}, user=user)


def approve_pr(pr, user):
    if pr.status != "Pending Approval":
        raise StockError("Purchase request tidak sedang menunggu persetujuan.")
    pr.approved_by_id = getattr(user, "id", None)
    _move(pr, "pr", "Approved", "approve", user)
    audit.log("APPROVE", "Purchase Request", pr.id, pr.number, new={"status": "Approved"}, user=user)


def reject_pr(pr, user, reason):
    if pr.status != "Pending Approval":
        raise StockError("Purchase request tidak sedang menunggu persetujuan.")
    if not (reason or "").strip():
        raise StockError("Alasan penolakan wajib diisi.")
    pr.rejection_reason = reason.strip()
    _move(pr, "pr", "Rejected", "reject", user, reason)
    audit.log("REJECT", "Purchase Request", pr.id, pr.number, new={"status": "Rejected", "reason": reason}, user=user)


def convert_pr_to_po(pr, supplier, user, eta=None, when=None):
    if pr.status != "Approved":
        raise StockError("Hanya purchase request Approved yang dapat dikonversi menjadi PO.")
    day = _day(when) if when else today()
    po = PurchaseOrder(number=next_number("PO", PurchaseOrder, day), order_date=day, supplier_id=supplier.id,
                       pr_id=pr.id, eta_date=eta or day + timedelta(days=supplier.lead_time_days),
                       status="Draft", created_by_id=getattr(user, "id", None),
                       notes=f"Dari {pr.number}")
    db.session.add(po)
    db.session.flush()
    for d in pr.details:
        po.details.append(PurchaseOrderDetail(item_id=d.item_id, quantity=d.quantity,
                                              unit_price=d.est_unit_cost or d.item.unit_price))
    _move(pr, "pr", "Converted", "convert", user, po.number)
    audit.log("CREATE", "Purchase Order", po.id, po.number, new={"from_pr": pr.number}, user=user)
    return po


# ----------------------------------------------------------------- purchase order
def submit_po(po, user):
    if po.status != "Draft":
        raise StockError("Hanya PO Draft yang dapat diajukan.")
    if not po.details:
        raise StockError("PO harus memiliki minimal satu barang.")
    _move(po, "po", "Pending Approval", "submit", user)
    audit.log("SUBMIT", "Purchase Order", po.id, po.number, new={"status": po.status}, user=user)


def approve_po(po, user, when=None):
    if po.status != "Pending Approval":
        raise StockError("PO tidak sedang menunggu persetujuan.")
    po.approved_by_id = getattr(user, "id", None)
    po.approved_at = _when(when)
    _move(po, "po", "Approved", "approve", user)
    audit.log("APPROVE", "Purchase Order", po.id, po.number, new={"status": "Approved"}, user=user)


def order_po(po, user, when=None):
    """Marks PO as sent to supplier. Physical stock does NOT change until goods are received."""
    if po.status != "Approved":
        raise StockError("PO harus berstatus Approved sebelum dipesan ke supplier.")
    po.ordered_at = _when(when)
    if not po.eta_date:
        po.eta_date = po.order_date + timedelta(days=po.supplier.lead_time_days)
    _move(po, "po", "Ordered", "order", user)
    audit.log("ORDER", "Purchase Order", po.id, po.number, new={"status": "Ordered", "eta": po.eta_date}, user=user)


def cancel_po(po, user, reason=""):
    if po.status in ("Received", "Cancelled"):
        raise StockError("PO yang sudah selesai atau dibatalkan tidak dapat dibatalkan.")
    if any(d.received_qty for d in po.details):
        raise StockError("PO yang sudah menerima sebagian barang tidak dapat dibatalkan.")
    _move(po, "po", "Cancelled", "cancel", user, reason)
    audit.log("CANCEL", "Purchase Order", po.id, po.number, new={"status": "Cancelled", "reason": reason}, user=user)
