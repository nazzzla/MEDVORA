"""Notification generation from real database conditions (deduplicated)."""
from datetime import datetime, timedelta

from flask_login import current_user
from sqlalchemy import or_

from ..extensions import db
from ..models import (InventoryRequest, Notification, NotificationRead, PurchaseOrder, StockOpname,
                      StockTransfer)
from ..utils import now, today
from .summary import ACTIVE_PO, expiry_rows, stock_summary

_last_run = {"t": None}
ALL = "admin,gudang,pengadaan,unit,kepala,manajemen"


def _candidates():
    """Return dict key -> (type, priority, title, message, link, roles) for conditions that are true now."""
    c = {}
    for iid, s in stock_summary().items():
        it = s["item"]
        link = f"/inventory/stock?q={it.code}"
        if s["status"] == "Habis" and it.min_stock > 0:
            c[f"STOCK_OUT:{iid}"] = ("Stok habis", "Tinggi", f"Stok {it.name} habis", f"{it.code} tidak memiliki stok tersedia.", link, "admin,gudang,pengadaan,kepala")
        elif s["status"] == "Kritis":
            c[f"STOCK_CRIT:{iid}"] = ("Stok kritis", "Tinggi", f"Stok {it.name} kritis", f"Tersedia {s['A']} {it.unit} (safety stock {it.safety_stock}).", link, "admin,gudang,pengadaan,kepala")
        elif s["status"] == "Menipis":
            c[f"STOCK_LOW:{iid}"] = ("Stok menipis", "Sedang", f"Stok {it.name} menipis", f"Tersedia {s['A']} {it.unit} (minimum {it.min_stock}).", link, "admin,gudang,pengadaan,kepala")
        elif s["status"] == "Overstock":
            c[f"STOCK_OVER:{iid}"] = ("Overstock", "Rendah", f"Overstock {it.name}", f"Usable {s['U']} {it.unit} melebihi maksimum {it.max_stock}.", link, "admin,gudang,kepala,manajemen")
    for r in expiry_rows():
        if r["cls"] in ("Peringatan", "Kedaluwarsa"):
            b = r["batch"]
            link = "/inventory/expiry?cls=" + r["cls"]
            if r["cls"] == "Kedaluwarsa":
                c[f"EXPIRED:{r['balance'].id}"] = ("Barang kedaluwarsa", "Tinggi", f"{r['item'].name} batch {b.batch_no} kedaluwarsa", f"{r['qty']} {r['item'].unit} di {r['warehouse'].name}.", link, "admin,gudang,kepala")
            else:
                c[f"NEAR_EXP:{r['balance'].id}"] = ("Mendekati kedaluwarsa", "Tinggi" if r["days"] <= 14 else "Sedang", f"{r['item'].name} kedaluwarsa dalam {r['days']} hari", f"Batch {b.batch_no}, {r['qty']} {r['item'].unit} di {r['warehouse'].name}.", link, "admin,gudang,kepala")
    for po in PurchaseOrder.query.filter(PurchaseOrder.status.in_(ACTIVE_PO)).all():
        if po.is_late:
            c[f"PO_LATE:{po.id}"] = ("PO terlambat", "Tinggi", f"PO {po.number} terlambat", f"ETA {po.eta_date:%d/%m/%Y} dari {po.supplier.name}.", f"/inventory/procurement/po/{po.id}", "admin,pengadaan,kepala")
    for r in InventoryRequest.query.filter_by(status="Diajukan").all():
        c[f"REQ_NEW:{r.id}"] = ("Permintaan baru", "Sedang", f"Permintaan {r.number} menunggu persetujuan", f"{r.department.name} - prioritas {r.priority}.", f"/inventory/requests/{r.id}", "admin,kepala")
    week = today() - timedelta(days=7)
    for r in InventoryRequest.query.filter(InventoryRequest.status.in_(["Disetujui", "Ditolak"]),
                                           InventoryRequest.approved_at >= datetime.combine(week, datetime.min.time())).all():
        t = "Permintaan disetujui" if r.status == "Disetujui" else "Permintaan ditolak"
        c[f"REQ_{r.status}:{r.id}"] = (t, "Sedang", f"{t}: {r.number}", r.rejection_reason or f"{r.department.name}", f"/inventory/requests/{r.id}", "admin,unit,gudang,kepala")
    for tr in StockTransfer.query.filter(StockTransfer.status == "Diterima", StockTransfer.received_at >= datetime.combine(week, datetime.min.time())).all():
        c[f"TR_RCV:{tr.id}"] = ("Distribusi diterima", "Rendah", f"Distribusi {tr.number} diterima", f"Tujuan {tr.dest.name}.", f"/inventory/transfers/{tr.id}", "admin,gudang,kepala")
    for op in StockOpname.query.filter_by(status="Menunggu Persetujuan").all():
        c[f"OPN_PEND:{op.id}"] = ("Stock opname menunggu persetujuan", "Sedang", f"Stock opname {op.number} menunggu persetujuan", op.warehouse.name, f"/inventory/opname/{op.id}", "admin,kepala")
    return c


def sync(force=False):
    """Create missing notifications and resolve those whose condition no longer holds."""
    if not force and _last_run["t"] and (now() - _last_run["t"]).total_seconds() < 20:
        return
    _last_run["t"] = now()
    cand = _candidates()
    open_rows = {n.key: n for n in Notification.query.filter_by(resolved=False).all()}
    for key, (typ, prio, title, msg, link, roles) in cand.items():
        if key in open_rows:
            continue
        db.session.add(Notification(key=key, type=typ, priority=prio, title=title, message=msg, link=link, roles=roles))
    for key, n in open_rows.items():
        if key not in cand:
            n.resolved, n.resolved_at = True, now()
    db.session.commit()


def force_sync():
    _last_run["t"] = None
    sync(force=True)


def _visible(q, user):
    key = user.role.key
    return q.filter(or_(Notification.roles == "*", Notification.roles.like(f"%{key}%")))


def unread_count(user):
    read_ids = db.session.query(NotificationRead.notification_id).filter_by(user_id=user.id)
    return _visible(Notification.query.filter_by(resolved=False), user).filter(~Notification.id.in_(read_ids)).count()


def list_for(user, status="all", priority=None, limit=50, include_resolved=False):
    q = _visible(Notification.query, user)
    if not include_resolved:
        q = q.filter_by(resolved=False)
    if priority:
        q = q.filter_by(priority=priority)
    rows = q.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(300).all()
    read = {r.notification_id for r in NotificationRead.query.filter_by(user_id=user.id).all()}
    prio = {"Tinggi": 0, "Sedang": 1, "Rendah": 2}
    rows.sort(key=lambda n: (n.id in read, prio.get(n.priority, 3), -n.id))
    out = [dict(n=n, read=n.id in read) for n in rows]
    if status == "unread":
        out = [o for o in out if not o["read"]]
    return out[:limit]


def mark_read(user, ids=None):
    q = _visible(Notification.query.filter_by(resolved=False), user)
    if ids is not None:
        q = q.filter(Notification.id.in_(ids))
    have = {r.notification_id for r in NotificationRead.query.filter_by(user_id=user.id).all()}
    for n in q.all():
        if n.id not in have:
            db.session.add(NotificationRead(notification_id=n.id, user_id=user.id))
    db.session.commit()
