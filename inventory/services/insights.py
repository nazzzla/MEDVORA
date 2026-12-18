"""MEDVORA Insights - rule-based inventory decision support (NOT machine learning).

Formulas
  Average Daily Consumption (ADC) = units issued for final consumption (type ISSUE, is_consumption)
                                    in the window / window days. Internal transfers are excluded.
  Days of Stock Remaining (DSR)   = Available Stock / ADC            (undefined when ADC = 0)
  Reorder Point (ROP)             = ADC x Lead Time + Safety Stock
  Inventory Position              = Available + Outstanding PO - Committed Demand
      * Available is already net of reservations; "committed" only counts approved requests that
        have NOT been reserved yet (status Disetujui), so demand is never subtracted twice.
  Recommended Order Qty           = max(0, Max Stock - Inventory Position), proposed when Position <= ROP
Data sufficiency: fewer than MIN_TX consumption transactions or less than MIN_DAYS of history is flagged
"data terbatas" and the figures are shown as indicative only.
"""
import math
from collections import defaultdict
from datetime import datetime, time, timedelta

from sqlalchemy import func

from ..extensions import db
from ..models import PurchaseOrder, StockIssue, StockMovement
from ..utils import fmt_date, rupiah, today
from .summary import (ACTIVE_PO, committed_by_item, expiry_rows, outstanding_po_by_item, stock_summary,
                      status_counts)

WINDOW_DAYS = 30
MIN_TX = 3
MIN_DAYS = 7
DEFAULT_LEAD_TIME = 7


def consumption_stats(window=WINDOW_DAYS):
    since = datetime.combine(today() - timedelta(days=window - 1), time.min)
    rows = (db.session.query(StockMovement.item_id, func.sum(StockMovement.qty_out),
                             func.count(func.distinct(StockMovement.ref_no)),
                             func.sum(StockMovement.qty_out * StockMovement.unit_cost))
            .join(StockIssue, StockIssue.id == StockMovement.ref_id)
            .filter(StockMovement.type == "ISSUE", StockMovement.is_consumption.is_(True),
                    StockMovement.ref_type == "issue", StockIssue.status == "Confirmed",
                    StockMovement.movement_date >= since)
            .group_by(StockMovement.item_id).all())
    first = {i: d for i, d in db.session.query(StockMovement.item_id, func.min(StockMovement.movement_date)).group_by(StockMovement.item_id)}
    out = {}
    for item_id, qty, tx, value in rows:
        hist = (today() - first[item_id].date()).days + 1 if item_id in first else 0
        w = max(1, min(window, hist))
        out[item_id] = dict(total=int(qty or 0), tx=int(tx or 0), value=float(value or 0), window=w,
                            adc=(qty or 0) / w, insufficient=(tx or 0) < MIN_TX or w < MIN_DAYS)
    return out, first


def analyze(window=WINDOW_DAYS):
    """Per item analysis dict list (used by the Insights page, dashboard and API)."""
    summ = stock_summary()
    cons, first = consumption_stats(window)
    po_out = outstanding_po_by_item()
    committed = committed_by_item()
    rows = []
    values = sorted([c["value"] for c in cons.values()], reverse=True)
    fast_cut = values[max(0, len(values) // 5 - 1)] if values else 0
    for item_id, s in summ.items():
        item = s["item"]
        c = cons.get(item_id)
        adc = c["adc"] if c else 0.0
        lead = item.supplier.lead_time_days if item.supplier else DEFAULT_LEAD_TIME
        A = s["A"]
        rop = math.ceil(adc * lead + item.safety_stock)
        position = A + po_out.get(item_id, 0) - committed.get(item_id, 0)
        rec = max(0, item.max_stock - position) if position <= rop or s["status"] in ("Habis", "Kritis", "Menipis") else 0
        dsr = (A / adc) if adc > 0 else None
        if dsr is None:
            risk = "Tidak ada pemakaian"
        elif dsr < lead:
            risk = "Tinggi"
        elif dsr < lead * 1.5 + 3:
            risk = "Sedang"
        else:
            risk = "Rendah"
        if c and c["value"] >= fast_cut and c["value"] > 0:
            mclass = "Fast-moving"
        elif s["U"] > 0 and (not c or (dsr is not None and dsr > 120)):
            mclass = "Slow-moving"
        else:
            mclass = "Normal"
        rows.append(dict(item=item, status=s["status"], A=A, U=s["U"], P=s["P"], Q=s["Q"], E=s["E"], R=s["R"],
                         adc=adc, lead=lead, rop=rop, position=position, po_out=po_out.get(item_id, 0),
                         committed=committed.get(item_id, 0), rec_qty=rec, dsr=dsr, risk=risk, mclass=mclass,
                         tx=(c or {}).get("tx", 0), consumed=(c or {}).get("total", 0),
                         cons_value=(c or {}).get("value", 0.0), insufficient=(c is None) or c["insufficient"],
                         window=(c or {}).get("window", window)))
    return rows


def _cap(n):
    return "Tinggi" if n == 1 else ("Sedang" if n == 2 else "Rendah")


def build_insights(limit=None):
    """Return (cards, analysis rows, suggested procurement list)."""
    rows = analyze()
    cards = []
    t = today()

    def add(prio, kind, title, item, explanation, data, calc, action, link, qty=0):
        cards.append(dict(priority=prio, kind=kind, title=title, item=item, explanation=explanation,
                          data=data, calc=calc, action=action, link=link, qty=qty,
                          rank={"Tinggi": 0, "Sedang": 1, "Rendah": 2}[prio]))

    for r in rows:
        it = r["item"]
        unit = it.unit
        if r["status"] == "Habis" and (it.min_stock > 0):
            add("Tinggi", "stockout", f"Stok {it.name} habis", it,
                "Tidak ada stok tersedia untuk penggunaan klinis di seluruh lokasi.",
                [("Stok tersedia", f"0 {unit}"), ("Stok minimum", f"{it.min_stock} {unit}"), ("Dalam pengadaan", f"{r['po_out']} {unit}")],
                f"Status Habis: Available = Fisik − Karantina − Kedaluwarsa − Dialokasikan = 0",
                f"Segera buat purchase request/PO {r['rec_qty']} {unit}." if r["rec_qty"] else "Pantau kedatangan PO.",
                ("inventory.purchase_requests", {}), r["rec_qty"])
        elif r["status"] == "Karantina":
            add("Sedang", "quarantine", f"Seluruh stok {it.name} sedang dikarantina", it,
                "Tidak ada stok yang dapat dipakai sampai karantina dilepas atau diganti.",
                [("Fisik", f"{r['P']} {unit}"), ("Karantina", f"{r['Q']} {unit}")],
                "Usable = Fisik − Karantina − Kedaluwarsa = 0", "Verifikasi mutu, lepas karantina atau retur ke supplier.",
                ("inventory.expiry", {}))
        elif r["dsr"] is not None and r["dsr"] < r["lead"] and r["status"] not in ("Habis", "Kedaluwarsa"):
            days = int(r["dsr"])
            add("Tinggi" if r["dsr"] < max(3, r["lead"] / 2) else "Sedang", "low_dsr",
                (f"Stok {it.name} diperkirakan mencukupi untuk {days} hari" if days >= 1 else f"Stok {it.name} diperkirakan habis dalam kurang dari 1 hari"), it,
                f"Stok lebih cepat habis dibanding lead time supplier ({r['lead']} hari).",
                [("Stok tersedia", f"{r['A']} {unit}"), ("Rata-rata pemakaian", f"{r['adc']:.1f} {unit}/hari"),
                 ("Lead time", f"{r['lead']} hari"), ("Dalam pengadaan", f"{r['po_out']} {unit}")],
                f"Days of Stock = {r['A']} / {r['adc']:.2f} = {r['dsr']:.1f} hari",
                f"Disarankan pengadaan {r['rec_qty']} {unit} {it.name}." if r["rec_qty"] else "PO aktif sudah mencakup kebutuhan.",
                ("inventory.purchase_requests", {}), r["rec_qty"])
        elif r["status"] in ("Kritis", "Menipis"):
            add("Tinggi" if r["status"] == "Kritis" else "Sedang", "low_stock",
                f"Stok {it.name} {r['status'].lower()}", it,
                f"Stok tersedia {r['A']} {unit} berada di bawah {'safety stock' if r['status'] == 'Kritis' else 'stok minimum'}.",
                [("Stok tersedia", f"{r['A']} {unit}"), ("Min / Safety", f"{it.min_stock} / {it.safety_stock} {unit}"),
                 ("Dalam pengadaan", f"{r['po_out']} {unit}")],
                f"Available {r['A']} ≤ {'Safety ' + str(it.safety_stock) if r['status'] == 'Kritis' else 'Min ' + str(it.min_stock)}",
                f"Disarankan pengadaan {r['rec_qty']} {unit}." if r["rec_qty"] else "PO aktif sudah mencakup kebutuhan.",
                ("inventory.purchase_requests", {}), r["rec_qty"])
        elif r["rec_qty"] > 0 and r["position"] <= r["rop"] and r["adc"] > 0:
            add("Sedang", "reorder", f"Disarankan pengadaan {r['rec_qty']} {unit} {it.name}", it,
                "Inventory position telah mencapai reorder point.",
                [("Inventory position", f"{r['position']} {unit}"), ("Reorder point", f"{r['rop']} {unit}"),
                 ("Stok maksimum", f"{it.max_stock} {unit}")],
                f"ROP = {r['adc']:.2f} × {r['lead']} + {it.safety_stock} = {r['rop']}; Qty = {it.max_stock} − {r['position']} = {r['rec_qty']}",
                "Buat purchase request.", ("inventory.purchase_requests", {}), r["rec_qty"])
        if r["status"] == "Overstock":
            add("Rendah", "overstock", f"Persediaan {it.name} melebihi batas maksimum", it,
                "Stok usable melebihi stok maksimum; tahan pengadaan dan pertimbangkan redistribusi.",
                [("Stok usable", f"{r['U']} {unit}"), ("Stok maksimum", f"{it.max_stock} {unit}"),
                 ("Kelebihan", f"{r['U'] - it.max_stock} {unit}")],
                f"Usable {r['U']} > Max {it.max_stock}", "Tunda pengadaan; distribusikan ke unit yang membutuhkan.",
                ("inventory.stock_monitor", {"status": "Overstock"}))
    # expiry
    grouped = {}
    for r in expiry_rows():
        if r["cls"] not in ("Kedaluwarsa", "Peringatan"):
            continue
        g = grouped.setdefault(r["batch"].id, dict(r, qty=0, places=[]))
        g["qty"] += r["qty"]
        g["places"].append(f"{r['warehouse'].name} ({r['qty']})")
    for r in grouped.values():
        it = r["item"]
        where = ", ".join(r["places"])
        if r["cls"] == "Kedaluwarsa":
            add("Tinggi", "expired", f"{it.name} batch {r['batch'].batch_no} telah kedaluwarsa", it,
                f"{r['qty']} {it.unit} kedaluwarsa pada {fmt_date(r['batch'].expiry_date)}; tidak dihitung sebagai stok tersedia.",
                [("Kuantitas", f"{r['qty']} {it.unit}"), ("Lokasi", where), ("Nilai", rupiah(r['qty'] * r['batch'].unit_cost))],
                f"Sisa hari = {r['days']} (≤ 0 = kedaluwarsa)", "Karantina lalu retur ke supplier atau musnahkan (otorisasi Kepala Inventory).",
                ("inventory.expiry", {"cls": "Kedaluwarsa"}))
        else:
            add("Tinggi" if r["days"] <= 14 else "Sedang", "expiry",
                f"{it.name} mendekati kedaluwarsa dalam {r['days']} hari", it,
                f"Batch {r['batch'].batch_no} ({r['qty']} {it.unit}) kedaluwarsa {fmt_date(r['batch'].expiry_date)}.",
                [("Kuantitas", f"{r['qty']} {it.unit}"), ("Lokasi", where), ("Sisa hari", f"{r['days']} hari")],
                f"Sisa hari = {fmt_date(r['batch'].expiry_date)} − hari ini = {r['days']}",
                "Prioritaskan pemakaian (FEFO) atau distribusikan ke unit pengguna.", ("inventory.expiry", {"cls": "Peringatan"}))
    for po in PurchaseOrder.query.filter(PurchaseOrder.status.in_(ACTIVE_PO)).all():
        if po.is_late:
            late = (t - po.eta_date).days
            add("Tinggi", "late_po", f"Purchase order {po.number} terlambat {late} hari", None,
                f"Estimasi kedatangan {fmt_date(po.eta_date)} dari {po.supplier.name} telah lewat.",
                [("Supplier", po.supplier.name), ("Sisa pesanan", f"{po.outstanding_qty} unit"), ("Nilai PO", rupiah(po.total))],
                f"Hari ini − ETA = {late} hari", "Hubungi supplier dan perbarui estimasi kedatangan.",
                ("inventory.po_detail", {"po_id": po.id}))
    cards.sort(key=lambda c: (c["rank"], c["title"]))
    proc = [r for r in rows if r["rec_qty"] > 0 and r["status"] in ("Habis", "Kritis", "Menipis") or
            (r["rec_qty"] > 0 and r["position"] <= r["rop"] and r["adc"] > 0)]
    proc.sort(key=lambda r: (r["dsr"] if r["dsr"] is not None else 9999))
    return (cards[:limit] if limit else cards), rows, proc


def health_overview(rows=None):
    rows = rows or analyze()
    counts = status_counts()
    total = max(1, sum(counts.values()))
    return dict(counts=counts, score=round(counts["Aman"] / total * 100),
                high_risk=len([r for r in rows if r["risk"] == "Tinggi"]),
                fast=len([r for r in rows if r["mclass"] == "Fast-moving"]),
                slow=len([r for r in rows if r["mclass"] == "Slow-moving"]),
                insufficient=len([r for r in rows if r["insufficient"] and r["adc"] == 0 and r["P"] > 0]))
