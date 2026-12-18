"""Report datasets built from real database records.

INVENTORY VALUATION METHOD (documented): stock is valued at the *acquisition unit cost of its batch*
(specific-batch cost recorded on goods receipt) x physical quantity on hand (including quarantined/expired
stock, which is reported separately). It is a financial valuation and is independent from the physical
FEFO/FIFO allocation used to pick batches for issue.
"""
from collections import defaultdict
from datetime import datetime, time, timedelta

from sqlalchemy import func

from ..extensions import db
from ..models import (Batch, Category, Department, InventoryRequest, Item, PurchaseOrder, StockBalance, StockIssue,
                      StockMovement, StockOpname, StockReceipt, StockReturn, StockTransfer, Supplier, Warehouse)
from ..utils import fmt_date, rupiah, today
from . import summary as sm

REPORT_TITLES = {
    "inventory": "Laporan Persediaan", "in": "Laporan Barang Masuk", "out": "Laporan Barang Keluar",
    "distribution": "Laporan Distribusi", "opname": "Laporan Stock Opname", "procurement": "Laporan Pengadaan",
    "expiry": "Laporan Kedaluwarsa", "returns": "Laporan Retur", "valuation": "Laporan Nilai Persediaan",
    "stockcard": "Kartu Stok Barang", "usage": "Laporan Penggunaan Barang per Unit", "history": "Riwayat Transaksi",
}
TYPE_LABEL = {"RECEIPT": "Barang Masuk", "ISSUE": "Barang Keluar", "TRANSFER_OUT": "Distribusi Keluar",
              "TRANSFER_IN": "Distribusi Masuk", "OPNAME_ADJ": "Penyesuaian Opname", "RETURN_IN": "Retur Masuk",
              "RETURN_OUT": "Retur Keluar", "DISPOSAL": "Pemusnahan", "REVERSAL": "Pembatalan"}


def _rng(f):
    s, e = f["start"], f["end"]
    return datetime.combine(s, time.min), datetime.combine(e, time.max)


def build(key, f):
    fn = globals().get("_r_" + key)
    if not fn:
        raise KeyError(key)
    data = fn(f)
    data.setdefault("money", [])
    data.setdefault("totals", [])
    data["title"] = REPORT_TITLES[key]
    data["period"] = f"{fmt_date(f['start'])} - {fmt_date(f['end'])}"
    return data


def _r_inventory(f):
    summ = sm.stock_summary(f.get("warehouse_id"))
    hosp = sm.stock_summary()
    vals = defaultdict(float)
    q = (db.session.query(StockBalance.item_id, func.sum(StockBalance.quantity * Batch.unit_cost))
         .join(Batch, Batch.id == StockBalance.batch_id))
    if f.get("warehouse_id"):
        q = q.filter(StockBalance.warehouse_id == f["warehouse_id"])
    for i, v in q.group_by(StockBalance.item_id):
        vals[i] = float(v or 0)
    rows, total = [], 0.0
    for iid, s in sorted(summ.items(), key=lambda kv: kv[1]["item"].name):
        it = s["item"]
        if f.get("category_id") and it.category_id != f["category_id"]:
            continue
        if f.get("status") and hosp[iid]["status"] != f["status"]:
            continue
        if s["P"] == 0 and not f.get("include_zero", True):
            continue
        rows.append([it.code, it.name, it.category.name, it.unit, s["P"], s["A"], s["Q"], s["E"], round(vals[iid]), hosp[iid]["status"]])
        total += vals[iid]
    return dict(columns=["Kode", "Barang", "Kategori", "Satuan", "Stok Fisik", "Tersedia", "Karantina", "Kedaluwarsa", "Nilai", "Status"],
                rows=rows, money=[8], totals=[4, 5, 8],
                summary=[("Jumlah jenis barang", len(rows)), ("Total nilai persediaan", rupiah(total)),
                         ("Barang habis", len([r for r in rows if r[9] == "Habis"])), ("Stok menipis/kritis", len([r for r in rows if r[9] in ("Menipis", "Kritis")]))],
                chart=dict(title="Nilai per kategori", labels=list(dict.fromkeys(r[2] for r in rows)),
                           values=[round(sum(r[8] for r in rows if r[2] == c)) for c in dict.fromkeys(r[2] for r in rows)]))


def _movement_query(f, types=None):
    lo, hi = _rng(f)
    q = StockMovement.query.join(Item, Item.id == StockMovement.item_id).filter(StockMovement.movement_date.between(lo, hi))
    if types:
        q = q.filter(StockMovement.type.in_(types))
    if f.get("category_id"):
        q = q.filter(Item.category_id == f["category_id"])
    if f.get("warehouse_id"):
        q = q.filter(StockMovement.warehouse_id == f["warehouse_id"])
    if f.get("department_id"):
        q = q.filter(StockMovement.department_id == f["department_id"])
    return q


def _r_history(f):
    ms = _movement_query(f).order_by(StockMovement.movement_date.desc(), StockMovement.id.desc()).limit(2000).all()
    rows = [[fmt_date(m.movement_date, True), TYPE_LABEL.get(m.type, m.type), m.ref_no, m.item.name, m.batch.batch_no, m.warehouse.name,
             m.qty_in, m.qty_out, m.user.full_name if m.user else "-"] for m in ms]
    c = defaultdict(int)
    for m in ms:
        c[TYPE_LABEL.get(m.type, m.type)] += 1
    return dict(columns=["Waktu", "Jenis", "Referensi", "Barang", "Batch", "Lokasi", "Masuk", "Keluar", "Petugas"], rows=rows, totals=[6, 7],
                summary=[("Jumlah pergerakan", len(rows)), ("Total masuk", sum(m.qty_in for m in ms)), ("Total keluar", sum(m.qty_out for m in ms)),
                         ("Batas tampilan", "2.000 baris terbaru")],
                chart=dict(title="Pergerakan per jenis", labels=list(c.keys()), values=list(c.values())))


def _r_in(f):
    ms = _movement_query(f, ["RECEIPT"]).order_by(StockMovement.movement_date.desc()).all()
    sid = f.get("supplier_id")
    rows, tot = [], 0.0
    daily = defaultdict(float)
    for m in ms:
        r = StockReceipt.query.get(m.ref_id)
        if sid and (not r or r.supplier_id != sid):
            continue
        val = m.qty_in * float(m.unit_cost)
        tot += val
        daily[m.movement_date.date()] += val
        rows.append([fmt_date(m.movement_date), m.ref_no, r.supplier.name if r and r.supplier else "-", m.item.name, m.batch.batch_no,
                     fmt_date(m.batch.expiry_date), m.warehouse.name, m.qty_in, round(float(m.unit_cost)), round(val)])
    return dict(columns=["Tanggal", "No. Transaksi", "Supplier", "Barang", "Batch", "Kedaluwarsa", "Lokasi", "Jumlah", "Harga", "Nilai"],
                rows=rows, money=[8, 9], totals=[7, 9],
                summary=[("Jumlah baris penerimaan", len(rows)), ("Total nilai masuk", rupiah(tot)), ("Dokumen", len({r[1] for r in rows}))],
                chart=dict(title="Nilai barang masuk per hari", labels=[d.strftime("%d/%m") for d in sorted(daily)], values=[round(daily[d]) for d in sorted(daily)]))


def _r_out(f):
    ms = _movement_query(f, ["ISSUE"]).order_by(StockMovement.movement_date.desc()).all()
    rows, tot = [], 0.0
    by_dept = defaultdict(float)
    for m in ms:
        val = m.qty_out * float(m.unit_cost)
        tot += val
        by_dept[m.department.name if m.department else "Non-pemakaian"] += val
        rows.append([fmt_date(m.movement_date), m.ref_no, m.department.name if m.department else "-", m.item.name, m.batch.batch_no, m.warehouse.name,
                     m.notes or "-", m.qty_out, round(val)])
    return dict(columns=["Tanggal", "No. Transaksi", "Unit Tujuan", "Barang", "Batch", "Lokasi Asal", "Keperluan", "Jumlah", "Nilai"],
                rows=rows, money=[8], totals=[7, 8],
                summary=[("Baris pengeluaran", len(rows)), ("Total nilai keluar", rupiah(tot)), ("Dokumen", len({r[1] for r in rows}))],
                chart=dict(title="Nilai keluar per unit", labels=list(by_dept), values=[round(v) for v in by_dept.values()]))


def _r_distribution(f):
    lo, hi = _rng(f)
    trs = StockTransfer.query.filter(StockTransfer.created_at.between(lo, hi)).order_by(StockTransfer.id.desc()).all()
    rows = []
    c = defaultdict(int)
    for t in trs:
        c[t.status] += 1
        rows.append([t.number, fmt_date(t.transfer_date), t.source.name, t.dest.name, t.request.number if t.request else "-", len(t.details),
                     sum(d.quantity for d in t.details), t.status, t.sender.full_name if t.sender else "-", t.receiver.full_name if t.receiver else "-"])
    return dict(columns=["No. Distribusi", "Tanggal", "Asal", "Tujuan", "Permintaan", "Jenis Barang", "Total Qty", "Status", "Pengirim", "Penerima"],
                rows=rows, totals=[5, 6], summary=[("Jumlah distribusi", len(rows)), ("Diterima", c["Diterima"]), ("Dalam perjalanan", c["Dalam Perjalanan"])],
                chart=dict(title="Distribusi per status", labels=list(c), values=list(c.values())))


def _r_opname(f):
    lo, hi = _rng(f)
    rows = []
    for op in StockOpname.query.filter(StockOpname.created_at.between(lo, hi)).order_by(StockOpname.id.desc()).all():
        for d in op.details:
            rows.append([op.number, fmt_date(op.opname_date), op.warehouse.name, d.item.name, d.batch.batch_no, d.system_qty, d.physical_qty,
                         d.difference, d.reason or "-", op.status])
    neg = sum(r[7] for r in rows if r[7] < 0)
    pos = sum(r[7] for r in rows if r[7] > 0)
    return dict(columns=["No. Opname", "Tanggal", "Lokasi", "Barang", "Batch", "Stok Sistem", "Stok Fisik", "Selisih", "Alasan", "Status"], rows=rows, totals=[7],
                summary=[("Baris dihitung", len(rows)), ("Selisih kurang", neg), ("Selisih lebih", pos)],
                chart=dict(title="Selisih opname", labels=["Kurang", "Lebih"], values=[abs(neg), pos]))


def _r_procurement(f):
    lo, hi = _rng(f)
    q = PurchaseOrder.query.filter(PurchaseOrder.order_date.between(lo.date(), hi.date()))
    if f.get("supplier_id"):
        q = q.filter_by(supplier_id=f["supplier_id"])
    rows, tot = [], 0.0
    c = defaultdict(float)
    for p in q.order_by(PurchaseOrder.order_date.desc()).all():
        rec = sum(d.received_qty for d in p.details)
        tq = sum(d.quantity for d in p.details)
        tot += float(p.total)
        c[p.status] += float(p.total)
        rows.append([p.number, fmt_date(p.order_date), p.supplier.name, len(p.details), tq, rec, tq - rec, round(float(p.total)), fmt_date(p.eta_date), p.status + (" (terlambat)" if p.is_late else "")])
    return dict(columns=["No. PO", "Tanggal", "Supplier", "Jenis", "Dipesan", "Diterima", "Sisa", "Total", "ETA", "Status"], rows=rows, money=[7], totals=[4, 5, 6, 7],
                summary=[("Jumlah PO", len(rows)), ("Total nilai PO", rupiah(tot)), ("PO terlambat", len([r for r in rows if "terlambat" in r[9]]))],
                chart=dict(title="Nilai PO per status", labels=list(c), values=[round(v) for v in c.values()]))


def _r_expiry(f):
    rows = []
    c = defaultdict(int)
    for r in sm.expiry_rows(f.get("warehouse_id")):
        if f.get("category_id") and r["item"].category_id != f["category_id"]:
            continue
        c[r["cls"]] += r["qty"]
        rows.append([r["item"].name, r["batch"].batch_no, r["warehouse"].name, r["qty"], fmt_date(r["batch"].expiry_date), r["days"], r["cls"],
                     round(r["qty"] * float(r["batch"].unit_cost)), r["recommendation"]])
    return dict(columns=["Barang", "Batch", "Lokasi", "Qty", "Kedaluwarsa", "Sisa Hari", "Status", "Nilai", "Rekomendasi"], rows=rows, money=[7], totals=[3, 7],
                summary=[("Baris batch", len(rows)), ("Kedaluwarsa", len([r for r in rows if r[6] == "Kedaluwarsa"])), ("Nilai berisiko (≤30 hari)", rupiah(sum(r[7] for r in rows if r[6] in ("Kedaluwarsa", "Peringatan"))))],
                chart=dict(title="Kuantitas per status expiry", labels=list(c), values=list(c.values())))


def _r_returns(f):
    lo, hi = _rng(f)
    rows = []
    c = defaultdict(int)
    for r in StockReturn.query.filter(StockReturn.return_date.between(lo.date(), hi.date())).order_by(StockReturn.id.desc()).all():
        for d in r.details:
            c[r.reason_type] += d.quantity
            rows.append([r.number, fmt_date(r.return_date), r.type, r.reason_type, d.item.name, d.batch.batch_no, d.quantity, d.condition, r.status])
    return dict(columns=["No. Retur", "Tanggal", "Jenis", "Alasan", "Barang", "Batch", "Qty", "Kondisi", "Status"], rows=rows, totals=[6],
                summary=[("Baris retur", len(rows)), ("Total qty", sum(r[6] for r in rows))],
                chart=dict(title="Qty retur per alasan", labels=list(c), values=list(c.values())))


def _r_valuation(f):
    q = (db.session.query(Category.name, Item.code, Item.name, func.sum(StockBalance.quantity), func.sum(StockBalance.quantity * Batch.unit_cost))
         .select_from(StockBalance).join(Batch, Batch.id == StockBalance.batch_id).join(Item, Item.id == StockBalance.item_id)
         .join(Category, Category.id == Item.category_id).filter(StockBalance.quantity > 0))
    if f.get("category_id"):
        q = q.filter(Item.category_id == f["category_id"])
    if f.get("warehouse_id"):
        q = q.filter(StockBalance.warehouse_id == f["warehouse_id"])
    rows = [[c, code, name, int(qty), round(float(v)), round(float(v) / int(qty))] for c, code, name, qty, v in q.group_by(Item.id).order_by(func.sum(StockBalance.quantity * Batch.unit_cost).desc()).all()]
    cats = defaultdict(float)
    for r in rows:
        cats[r[0]] += r[4]
    total = sum(r[4] for r in rows)
    return dict(columns=["Kategori", "Kode", "Barang", "Qty Fisik", "Nilai", "Biaya Rata-rata"], rows=rows, money=[4, 5], totals=[3, 4],
                summary=[("Total nilai persediaan", rupiah(total)), ("Jenis barang", len(rows)), ("Metode", "Biaya perolehan per batch")],
                chart=dict(title="Nilai per kategori", labels=list(cats), values=[round(v) for v in cats.values()]))


def _r_stockcard(f):
    item = db.session.get(Item, f.get("item_id")) if f.get("item_id") else None
    if not item:
        return dict(columns=["Tanggal", "Referensi", "Jenis", "Lokasi", "Batch", "Masuk", "Keluar", "Saldo", "Petugas"], rows=[], needs_item=True,
                    summary=[("Pilih barang", "Gunakan filter barang untuk menampilkan kartu stok")])
    lo, hi = _rng(f)
    base = StockMovement.query.filter(StockMovement.item_id == item.id)
    if f.get("warehouse_id"):
        base = base.filter(StockMovement.warehouse_id == f["warehouse_id"])
    # internal transfers are shown but net to zero at hospital level; balance is per selected scope
    opening = base.filter(StockMovement.movement_date < lo).with_entities(func.coalesce(func.sum(StockMovement.qty_in - StockMovement.qty_out), 0)).scalar()
    bal = int(opening or 0)
    rows = [[fmt_date(lo), "-", "Saldo awal", "-", "-", "", "", bal, ""]]
    for m in base.filter(StockMovement.movement_date.between(lo, hi)).order_by(StockMovement.movement_date, StockMovement.id).all():
        if not f.get("warehouse_id") and m.type in ("TRANSFER_IN", "TRANSFER_OUT"):
            pass
        bal += m.qty_in - m.qty_out
        rows.append([fmt_date(m.movement_date, True), m.ref_no, TYPE_LABEL.get(m.type, m.type), m.warehouse.name, m.batch.batch_no, m.qty_in or "", m.qty_out or "", bal, m.user.full_name if m.user else "-"])
    tin = sum(r[5] for r in rows if r[5] != "")
    tout = sum(r[6] for r in rows if r[6] != "")
    return dict(columns=["Tanggal", "Referensi", "Jenis", "Lokasi", "Batch", "Masuk", "Keluar", "Saldo", "Petugas"], rows=rows,
                summary=[("Barang", f"{item.code} - {item.name}"), ("Saldo awal", rows[0][7]), ("Total masuk", tin), ("Total keluar", tout), ("Saldo akhir", bal)],
                chart=dict(title="Saldo berjalan", labels=[r[0][:6] for r in rows], values=[r[7] for r in rows]),
                note="Saldo dihitung berurutan dari ledger pergerakan stok (lokasi terpilih atau seluruh rumah sakit).")


def _r_usage(f):
    ms = _movement_query(f, ["ISSUE"]).filter(StockMovement.is_consumption.is_(True)).all()
    agg = defaultdict(lambda: [0, 0.0])
    by_dept = defaultdict(float)
    for m in ms:
        d = m.department.name if m.department else "-"
        a = agg[(d, m.item.name, m.item.unit)]
        a[0] += m.qty_out
        a[1] += m.qty_out * float(m.unit_cost)
        by_dept[d] += m.qty_out * float(m.unit_cost)
    rows = [[d, n, u, q, round(v)] for (d, n, u), (q, v) in sorted(agg.items(), key=lambda kv: -kv[1][1])]
    return dict(columns=["Unit", "Barang", "Satuan", "Qty Terpakai", "Nilai"], rows=rows, money=[4], totals=[4],
                summary=[("Total nilai pemakaian", rupiah(sum(r[4] for r in rows))), ("Kombinasi unit-barang", len(rows)),
                         ("Catatan", "Hanya pemakaian akhir; distribusi antarunit tidak dihitung")],
                chart=dict(title="Nilai pemakaian per unit", labels=list(by_dept), values=[round(v) for v in by_dept.values()]))
