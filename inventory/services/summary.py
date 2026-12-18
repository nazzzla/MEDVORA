"""Read-side analytics on stock: status rules, KPIs, expiry classification, chart series.

STOCK STATUS RULES (item level, hospital-wide, in priority order)
  P = physical, Q = quarantined, E = in expired/damaged batches (not already quarantined),
  R = reserved, U = P - Q - E (usable), A = U - R (available)
  1. P == 0                         -> Habis
  2. U <= 0                         -> Karantina (Q>0) / Kedaluwarsa (E>0) / Habis
  3. A <= 0                         -> Habis        (everything usable is already allocated)
  4. A <= safety_stock              -> Kritis
  5. A <= min_stock                 -> Menipis
  6. U >  max_stock (max>0)         -> Overstock
  7. otherwise                      -> Aman
"""
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func

from ..extensions import db
from ..models import (Batch, Category, Department, InventoryRequest, InventoryRequestDetail, Item,
                      PurchaseOrder, PurchaseOrderDetail, StockBalance, StockMovement, StockReservation,
                      StockTransfer, StockTransferDetail, Warehouse)
from ..utils import MONTHS_ID, today

STATUS_META = {
    "Aman": ("success", "check-circle-2", "Stok mencukupi"),
    "Menipis": ("warning", "trending-down", "Di bawah stok minimum"),
    "Kritis": ("danger", "alert-triangle", "Di bawah safety stock"),
    "Habis": ("danger", "x-circle", "Tidak ada stok tersedia"),
    "Overstock": ("info", "layers", "Melebihi stok maksimum"),
    "Karantina": ("purple", "shield-alert", "Seluruh stok dikarantina"),
    "Kedaluwarsa": ("danger", "calendar-x", "Seluruh stok kedaluwarsa"),
}
STATUS_ORDER = ["Habis", "Kritis", "Menipis", "Kedaluwarsa", "Karantina", "Overstock", "Aman"]
ACTIVE_PO = ("Ordered", "Partially Received")


def item_status(P, Q, E, R, mn, safety, mx):
    U = P - Q - E
    if P <= 0:
        return "Habis"
    if U <= 0:
        return "Karantina" if Q > 0 else ("Kedaluwarsa" if E > 0 else "Habis")
    A = U - R
    if A <= 0:
        return "Habis"
    if A <= safety:
        return "Kritis"
    if A <= mn:
        return "Menipis"
    if mx > 0 and U > mx:
        return "Overstock"
    return "Aman"


def stock_summary(warehouse_id=None, only_active=True):
    """{item_id: dict(P,Q,E,R,U,A,status,item)} for the scope (hospital or one warehouse)."""
    rows = (db.session.query(StockBalance, Batch).join(Batch, Batch.id == StockBalance.batch_id)
            .filter(StockBalance.quantity > 0))
    if warehouse_id:
        rows = rows.filter(StockBalance.warehouse_id == warehouse_id)
    agg = defaultdict(lambda: dict(P=0, Q=0, E=0, R=0))
    t = today()
    for bal, batch in rows:
        a = agg[bal.item_id]
        a["P"] += bal.quantity
        a["R"] += bal.reserved
        if batch.is_expired(t) or batch.condition != "Baik":
            a["E"] += bal.quantity - bal.quarantined
            a["Q"] += bal.quarantined
        else:
            a["Q"] += bal.quarantined
    out = {}
    q = Item.query
    if only_active:
        q = q.filter_by(status="Aktif")
    for item in q.all():
        a = agg.get(item.id, dict(P=0, Q=0, E=0, R=0))
        U = a["P"] - a["Q"] - a["E"]
        A = max(0, U - a["R"])
        out[item.id] = dict(item=item, **a, U=U, A=A,
                            status=item_status(a["P"], a["Q"], a["E"], a["R"], item.min_stock, item.safety_stock, item.max_stock))
    return out


def status_counts(summary=None):
    summary = summary or stock_summary()
    c = {s: 0 for s in STATUS_ORDER}
    for v in summary.values():
        c[v["status"]] += 1
    return c


def outstanding_po_by_item():
    rows = (db.session.query(PurchaseOrderDetail.item_id,
                             func.sum(PurchaseOrderDetail.quantity - PurchaseOrderDetail.received_qty))
            .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderDetail.po_id)
            .filter(PurchaseOrder.status.in_(ACTIVE_PO)).group_by(PurchaseOrderDetail.item_id).all())
    return {i: int(q or 0) for i, q in rows if (q or 0) > 0}


def committed_by_item():
    """Approved requests not yet reserved by a prepared transfer (status Disetujui)."""
    rows = (db.session.query(InventoryRequestDetail.item_id, func.sum(InventoryRequestDetail.approved_qty))
            .join(InventoryRequest, InventoryRequest.id == InventoryRequestDetail.request_id)
            .filter(InventoryRequest.status == "Disetujui").group_by(InventoryRequestDetail.item_id).all())
    return {i: int(q or 0) for i, q in rows}


def inventory_value(warehouse_id=None):
    q = (db.session.query(func.coalesce(func.sum(StockBalance.quantity * Batch.unit_cost), 0))
         .join(Batch, Batch.id == StockBalance.batch_id))
    if warehouse_id:
        q = q.filter(StockBalance.warehouse_id == warehouse_id)
    return q.scalar() or 0


def in_transit_value():
    return (db.session.query(func.coalesce(func.sum(StockTransferDetail.quantity * Batch.unit_cost), 0))
            .join(StockTransfer, StockTransfer.id == StockTransferDetail.transfer_id)
            .join(Batch, Batch.id == StockTransferDetail.batch_id)
            .filter(StockTransfer.status == "Dalam Perjalanan").scalar() or 0)


# --------------------------------------------------------------------------- expiry
def classify_days(days):
    if days is None:
        return "Tanpa Expiry"
    if days <= 0:
        return "Kedaluwarsa"
    if days <= 30:
        return "Peringatan"
    if days <= 90:
        return "Perhatian"
    return "Aman"


def expiry_recommendation(cls, qty_quarantined=0):
    return {
        "Kedaluwarsa": "Pisahkan ke karantina, lalu retur ke supplier atau ajukan pemusnahan terotorisasi.",
        "Peringatan": "Prioritaskan pemakaian (FEFO), distribusikan ke unit pengguna, atau negosiasi retur supplier.",
        "Perhatian": "Pantau pemakaian; pastikan FEFO diterapkan dan hindari pengadaan berlebih.",
        "Aman": "Tidak perlu tindakan.",
    }.get(cls, "-")


def expiry_rows(warehouse_id=None, cls=None, include_empty=False):
    """Rows of batches that carry stock, with expiry classification."""
    q = (StockBalance.query.join(Batch, Batch.id == StockBalance.batch_id)
         .filter(Batch.expiry_date.isnot(None)))
    if not include_empty:
        q = q.filter(StockBalance.quantity > 0)
    if warehouse_id:
        q = q.filter(StockBalance.warehouse_id == warehouse_id)
    t = today()
    out = []
    for bal in q.order_by(Batch.expiry_date).all():
        days = bal.batch.days_left(t)
        c = classify_days(days)
        if cls and c != cls:
            continue
        out.append(dict(balance=bal, batch=bal.batch, item=bal.item, warehouse=bal.warehouse, days=days,
                        cls=c, qty=bal.quantity, recommendation=expiry_recommendation(c)))
    return out


# --------------------------------------------------------------------------- KPIs
def dashboard_kpis():
    summary = stock_summary()
    counts = status_counts(summary)
    t = today()
    exp = expiry_rows()
    near = [r for r in exp if r["cls"] in ("Peringatan", "Perhatian")]
    val_now = inventory_value() + in_transit_value()
    # previous-period comparison derived from the ledger (transfers conserve value)
    cutoff = t - timedelta(days=30)
    net = (db.session.query(func.coalesce(func.sum((StockMovement.qty_in - StockMovement.qty_out) * StockMovement.unit_cost), 0))
           .filter(StockMovement.movement_date >= cutoff,
                   ~StockMovement.type.in_(["TRANSFER_IN", "TRANSFER_OUT"])).scalar() or 0)
    val_prev = val_now - net
    delta = None
    first = db.session.query(func.min(StockMovement.movement_date)).scalar()
    if first and first.date() <= cutoff and val_prev > 0:
        delta = float((val_now - val_prev) / val_prev * 100)
    return dict(
        total_items=len(summary),
        total_value=val_now,
        value_delta=delta,
        total_locations=Warehouse.query.filter_by(active=True).count(),
        low=counts["Menipis"] + counts["Kritis"], critical=counts["Kritis"],
        out=counts["Habis"], counts=counts,
        near_expiry=len(near), warn_30=len([r for r in near if r["cls"] == "Peringatan"]),
        expired_batches=len([r for r in exp if r["cls"] == "Kedaluwarsa"]),
        pending_requests=InventoryRequest.query.filter_by(status="Diajukan").count(),
        active_po=PurchaseOrder.query.filter(PurchaseOrder.status.in_(["Pending Approval", "Approved", "Ordered", "Partially Received"])).count(),
        late_po=len([p for p in PurchaseOrder.query.filter(PurchaseOrder.status.in_(ACTIVE_PO)).all() if p.is_late]),
        summary=summary,
    )


# --------------------------------------------------------------------------- charts
def _buckets(start, end):
    days = (end - start).days + 1
    out = []
    if days <= 31:
        d = start
        while d <= end:
            out.append((f"{d.day} {MONTHS_ID[d.month - 1]}", d, d))
            d += timedelta(days=1)
    elif days <= 100:
        d = start
        while d <= end:
            e = min(end, d + timedelta(days=6))
            out.append((f"{d.day} {MONTHS_ID[d.month - 1]}", d, e))
            d = e + timedelta(days=1)
    else:
        d = start
        while d <= end:
            nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
            e = min(end, nxt - timedelta(days=1))
            out.append((f"{MONTHS_ID[d.month - 1]} {str(d.year)[2:]}", d, e))
            d = nxt
    return out


def chart_data(start, end):
    buckets = _buckets(start, end)
    from datetime import datetime, time
    lo = datetime.combine(start, time.min)
    hi = datetime.combine(end, time.max)
    mv = StockMovement.query.filter(StockMovement.movement_date >= lo, StockMovement.movement_date <= hi).all()
    labels = [b[0] for b in buckets]

    def idx(d):
        for i, (_, s, e) in enumerate(buckets):
            if s <= d <= e:
                return i
        return None

    inflow, outflow = [0.0] * len(buckets), [0.0] * len(buckets)
    by_dept, by_item = defaultdict(float), defaultdict(float)
    for m in mv:
        i = idx(m.movement_date.date())
        if i is None:
            continue
        cost = float(m.unit_cost)
        if m.type == "RECEIPT":
            inflow[i] += m.qty_in * cost
        if m.type == "ISSUE":
            outflow[i] += m.qty_out * cost
            if m.is_consumption:
                by_dept[m.department_id] += m.qty_out * cost
                by_item[m.item_id] += m.qty_out * cost
    depts = {d.id: d.name for d in Department.query.all()}
    dept_rows = sorted(((depts.get(k, "Lainnya"), v) for k, v in by_dept.items()), key=lambda x: -x[1])[:8]
    items = {i.id: i.name for i in Item.query.filter(Item.id.in_(list(by_item.keys()) or [0])).all()}
    top_rows = sorted(((items.get(k, "?"), v) for k, v in by_item.items()), key=lambda x: -x[1])[:8]

    # category distribution (current stock value)
    cat = (db.session.query(Category.name, func.sum(StockBalance.quantity * Batch.unit_cost))
           .select_from(StockBalance).join(Batch, Batch.id == StockBalance.batch_id)
           .join(Item, Item.id == StockBalance.item_id).join(Category, Category.id == Item.category_id)
           .group_by(Category.name).all())
    cat_rows = sorted(((n, float(v or 0)) for n, v in cat if v), key=lambda x: -x[1])

    # inventory value trend (backwards from current value; transfers conserve value)
    v_now = float(inventory_value() + in_transit_value())
    after = (StockMovement.query.filter(StockMovement.movement_date > lo,
                                        ~StockMovement.type.in_(["TRANSFER_IN", "TRANSFER_OUT"])).all())
    value_series = []
    for _, s, e in buckets:
        net = sum((m.qty_in - m.qty_out) * float(m.unit_cost) for m in after if m.movement_date.date() > e)
        value_series.append(round(v_now - net))

    # procurement trend: PO value by order date
    po_series = [0.0] * len(buckets)
    for po in PurchaseOrder.query.filter(PurchaseOrder.order_date >= start, PurchaseOrder.order_date <= end,
                                         PurchaseOrder.status.notin_(["Draft", "Cancelled"])).all():
        i = idx(po.order_date)
        if i is not None:
            po_series[i] += float(po.total)

    counts = status_counts()
    return dict(
        labels=labels, inflow=[round(x) for x in inflow], outflow=[round(x) for x in outflow],
        category=dict(labels=[c[0] for c in cat_rows], values=[round(c[1]) for c in cat_rows]),
        departments=dict(labels=[d[0] for d in dept_rows], values=[round(d[1]) for d in dept_rows]),
        value=value_series,
        top_items=dict(labels=[t[0] for t in top_rows], values=[round(t[1]) for t in top_rows]),
        status=dict(labels=[s for s in STATUS_ORDER if counts[s]], values=[counts[s] for s in STATUS_ORDER if counts[s]]),
        procurement=[round(x) for x in po_series],
    )
