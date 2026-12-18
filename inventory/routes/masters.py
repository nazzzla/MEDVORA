"""Master Barang, Kategori, Lokasi Penyimpanan."""
import io
from collections import defaultdict
from datetime import datetime, time, timedelta

from flask import Response, abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from sqlalchemy import func

from ..extensions import db
from ..models import (Batch, Category, InventoryRequestDetail, Item, PurchaseOrderDetail, StockBalance,
                      StockIssueDetail, StockMovement, StockReceiptDetail, StockTransfer, StockTransferDetail,
                      Supplier, UserPreference, Warehouse)
from ..permissions import require
from ..services import audit, summary
from ..services.exporter import export_xlsx
from ..services.numbering import next_code
from ..utils import paginate, to_decimal, to_int, today
from . import bp
from .helpers import attempt


def _item_rows(args, only_filters=False):
    summ = summary.stock_summary(only_active=False)
    q = Item.query.join(Category, Category.id == Item.category_id)
    if args.get("q"):
        like = f"%{args['q'].strip()}%"
        q = q.filter((Item.name.ilike(like)) | (Item.code.ilike(like)) | (Item.barcode.ilike(like)) | (Item.brand.ilike(like)))
    if args.get("category"):
        q = q.filter(Item.category_id == to_int(args["category"]))
    if args.get("kind"):
        q = q.filter(Item.kind == args["kind"])
    st = args.get("active", "Aktif")
    if st in ("Aktif", "Nonaktif"):
        q = q.filter(Item.status == st)
    sort = args.get("sort", "name")
    col = {"code": Item.code, "name": Item.name, "price": Item.unit_price, "category": Category.name}.get(sort, Item.name)
    q = q.order_by(col.desc() if args.get("dir") == "desc" else col.asc())
    items = q.all()
    rows = [dict(item=i, s=summ.get(i.id)) for i in items]
    if args.get("status"):
        rows = [r for r in rows if r["s"] and r["s"]["status"] == args["status"]]
    return rows


@bp.route("/items")
@require("items.view")
def items():
    rows = _item_rows(request.args)
    page = paginate(rows, request.args.get("page"), 18 if request.args.get("v") == "card" else 15)
    saved = UserPreference.query.filter_by(user_id=current_user.id, key="filters:items").first()
    return render_template("inventory/items.html", page=page, cats=Category.query.order_by(Category.name).all(),
                           args=request.args, view=request.args.get("v", "table"), saved_filter=saved.value if saved else "",
                           statuses=list(summary.STATUS_META))


@bp.route("/items/export")
@require("items.view")
def items_export():
    rows = _item_rows(request.args)
    data = [[r["item"].code, r["item"].name, r["item"].category.name, r["item"].kind, r["item"].brand, r["item"].unit,
             float(r["item"].unit_price), r["item"].min_stock, r["item"].max_stock, r["item"].safety_stock,
             r["s"]["A"] if r["s"] else 0, r["s"]["status"] if r["s"] else "-", r["item"].status] for r in rows]
    cols = ["Kode", "Nama Barang", "Kategori", "Jenis", "Merek", "Satuan", "Harga Satuan", "Min", "Max", "Safety",
            "Stok Tersedia", "Status Stok", "Status"]
    buf = export_xlsx("Master Barang", cols, data, money_cols=[6], summary=[("Jumlah barang", len(data))])
    audit.log("EXPORT", "Master Barang", None, "xlsx")
    db.session.commit()
    return send_file(buf, as_attachment=True, download_name=f"medvora-master-barang-{today():%Y%m%d}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def _validate_item(form, item=None):
    errors = {}
    name = (form.get("name") or "").strip()
    if not name:
        errors["name"] = "Nama barang wajib diisi."
    cat = db.session.get(Category, to_int(form.get("category_id")))
    if not cat:
        errors["category_id"] = "Kategori wajib dipilih."
    unit = (form.get("unit") or "").strip()
    if not unit:
        errors["unit"] = "Satuan wajib diisi."
    price = to_decimal(form.get("unit_price"))
    if price < 0:
        errors["unit_price"] = "Harga tidak boleh negatif."
    mn, mx, sf = to_int(form.get("min_stock")), to_int(form.get("max_stock")), to_int(form.get("safety_stock"))
    if min(mn, mx, sf) < 0:
        errors["min_stock"] = "Nilai stok tidak boleh negatif."
    elif not (sf <= mn <= mx):
        errors["safety_stock"] = "Syarat: safety stock ≤ minimum ≤ maksimum."
    kind = form.get("kind", "Medis")
    if kind not in ("Medis", "Nonmedis"):
        errors["kind"] = "Jenis tidak valid."
    barcode = (form.get("barcode") or "").strip() or None
    if barcode:
        other = Item.query.filter(Item.barcode == barcode)
        if item:
            other = other.filter(Item.id != item.id)
        if other.first():
            errors["barcode"] = "Barcode sudah dipakai barang lain."
    return errors, dict(name=name, category=cat, unit=unit, price=price, mn=mn, mx=mx, sf=sf, kind=kind, barcode=barcode)


def _apply_item(item, form, v):
    item.name, item.category_id, item.unit, item.unit_price = v["name"], v["category"].id, v["unit"], v["price"]
    item.min_stock, item.max_stock, item.safety_stock, item.kind, item.barcode = v["mn"], v["mx"], v["sf"], v["kind"], v["barcode"]
    item.brand = (form.get("brand") or "").strip() or None
    item.description = (form.get("description") or "").strip()[:500] or None
    item.supplier_id = to_int(form.get("supplier_id")) or None
    item.has_expiry = form.get("has_expiry") == "on"


@bp.route("/items/new", methods=["GET", "POST"])
@require("items.manage")
def item_new():
    errors, form = {}, request.form
    if request.method == "POST":
        errors, v = _validate_item(form)
        if not errors:
            item = Item(code=next_code("BRG", Item, Item.code), name=v["name"], category_id=v["category"].id, unit=v["unit"])
            _apply_item(item, form, v)
            db.session.add(item)
            db.session.flush()
            if not item.barcode:
                item.barcode = f"899{item.id:09d}"
            audit.log("CREATE", "Master Barang", item.id, item.code, new={"name": item.name})
            db.session.commit()
            flash(f"Barang {item.code} - {item.name} berhasil ditambahkan.", "success")
            return redirect(url_for("inventory.items"))
        flash("Periksa kembali isian formulir.", "danger")
    return render_template("inventory/item_form.html", item=None, errors=errors, form=form,
                           cats=Category.query.filter_by(active=True).all(), sups=Supplier.query.filter_by(status="Aktif").all())


@bp.route("/items/<int:item_id>/edit", methods=["GET", "POST"])
@require("items.manage")
def item_edit(item_id):
    item = db.get_or_404(Item, item_id)
    errors, form = {}, request.form
    if request.method == "POST":
        errors, v = _validate_item(form, item)
        if not errors:
            old = dict(name=item.name, price=float(item.unit_price), min=item.min_stock, max=item.max_stock, safety=item.safety_stock)
            _apply_item(item, form, v)
            audit.log("UPDATE", "Master Barang", item.id, item.code, old=old,
                      new=dict(name=item.name, price=float(item.unit_price), min=item.min_stock, max=item.max_stock, safety=item.safety_stock))
            db.session.commit()
            flash("Perubahan data barang disimpan.", "success")
            return redirect(url_for("inventory.items"))
        flash("Periksa kembali isian formulir.", "danger")
    return render_template("inventory/item_form.html", item=item, errors=errors, form=form if request.method == "POST" else None,
                           cats=Category.query.filter_by(active=True).all(), sups=Supplier.query.filter_by(status="Aktif").all())


@bp.route("/items/<int:item_id>/toggle", methods=["POST"])
@require("items.manage")
def item_toggle(item_id):
    item = db.get_or_404(Item, item_id)
    old = item.status
    if old == "Aktif":
        s = summary.stock_summary().get(item.id)
        if s and s["P"] > 0:
            flash(f"{item.name} masih memiliki {s['P']} {item.unit} stok fisik; nonaktifkan setelah stok habis/dipindahkan.", "warning")
            return redirect(request.referrer or url_for("inventory.items"))
    item.status = "Nonaktif" if old == "Aktif" else "Aktif"
    audit.log("UPDATE", "Master Barang", item.id, item.code, old={"status": old}, new={"status": item.status})
    db.session.commit()
    flash(f"{item.name} {'dinonaktifkan' if item.status == 'Nonaktif' else 'diaktifkan kembali'}.", "success")
    return redirect(request.referrer or url_for("inventory.items"))


@bp.route("/items/<int:item_id>/delete", methods=["POST"])
@require("users.manage")
def item_delete(item_id):
    item = db.get_or_404(Item, item_id)
    used = (StockMovement.query.filter_by(item_id=item.id).count() or StockReceiptDetail.query.filter_by(item_id=item.id).count()
            or StockIssueDetail.query.filter_by(item_id=item.id).count() or PurchaseOrderDetail.query.filter_by(item_id=item.id).count()
            or InventoryRequestDetail.query.filter_by(item_id=item.id).count() or StockTransferDetail.query.filter_by(item_id=item.id).count())
    if used:
        flash("Barang memiliki riwayat transaksi dan tidak dapat dihapus permanen. Gunakan Nonaktifkan.", "warning")
        return redirect(url_for("inventory.items"))
    SupplierItem = __import__("inventory.models", fromlist=["SupplierItem"]).SupplierItem
    SupplierItem.query.filter_by(item_id=item.id).delete()
    audit.log("DELETE", "Master Barang", item.id, item.code, old={"name": item.name})
    db.session.delete(item)
    db.session.commit()
    flash("Barang tanpa transaksi dihapus.", "success")
    return redirect(url_for("inventory.items"))


@bp.route("/items/<int:item_id>")
@require("items.view")
def item_detail(item_id):
    item = db.get_or_404(Item, item_id)
    s = summary.stock_summary(only_active=False).get(item.id)
    balances = (StockBalance.query.join(Batch, Batch.id == StockBalance.batch_id)
                .filter(StockBalance.item_id == item.id, StockBalance.quantity > 0)
                .order_by(Batch.expiry_date, StockBalance.warehouse_id).all())
    by_wh = defaultdict(lambda: dict(P=0, A=0))
    for b in balances:
        by_wh[b.warehouse.name]["P"] += b.quantity
        by_wh[b.warehouse.name]["A"] += b.available
    moves = StockMovement.query.filter_by(item_id=item.id).order_by(StockMovement.movement_date.desc(), StockMovement.id.desc()).limit(10).all()
    since = datetime.combine(today() - timedelta(days=29), time.min)
    daily = defaultdict(int)
    for m in StockMovement.query.filter(StockMovement.item_id == item.id, StockMovement.is_consumption.is_(True),
                                        StockMovement.type == "ISSUE", StockMovement.movement_date >= since):
        daily[m.movement_date.date()] += m.qty_out
    trend = [dict(label=f"{(today() - timedelta(days=29 - i)):%d/%m}", v=daily.get(today() - timedelta(days=29 - i), 0)) for i in range(30)]
    expiries = sorted({(b.batch.expiry_date, b.batch.batch_no, b.batch.expiry_class(), b.batch.days_left()) for b in balances if b.batch.expiry_date})
    return render_template("inventory/item_detail.html", item=item, s=s, balances=balances, by_wh=dict(by_wh), moves=moves,
                           trend=trend, expiries=expiries, in_transit=__import__("inventory.services.stock", fromlist=["x"]).in_transit_qty(item.id))


@bp.route("/items/<int:item_id>/barcode.svg")
@require("items.view")
def item_barcode(item_id):
    from reportlab.graphics import renderSVG
    from reportlab.graphics.barcode import createBarcodeDrawing
    item = db.get_or_404(Item, item_id)
    kind = request.args.get("type", "code128")
    value = item.barcode or item.code
    if kind == "qr":
        d = createBarcodeDrawing("QR", value=f"MEDVORA|{item.code}|{value}", barWidth=140, barHeight=140)
    else:
        d = createBarcodeDrawing("Code128", value=value, barHeight=46, humanReadable=True, width=230)
    svg = renderSVG.drawToString(d)
    return Response(svg, mimetype="image/svg+xml")


@bp.route("/items/lookup")
@require("items.view")
def item_lookup():
    """Barcode / code lookup: manual entry or a keyboard-wedge scanner (types digits + Enter)."""
    code = (request.args.get("code") or "").strip()
    item = Item.query.filter((Item.barcode == code) | (Item.code == code.upper())).first() if code else None
    if not item:
        return jsonify(success=False, error={"code": "not_found", "message": "Barang tidak ditemukan"}), 404
    return jsonify(success=True, url=url_for("inventory.item_detail", item_id=item.id), name=item.name, code=item.code)


# ------------------------------------------------------------------ categories
@bp.route("/categories")
@require("categories.view")
def categories():
    summ = summary.stock_summary()
    cats = []
    for c in Category.query.order_by(Category.name).all():
        items = [v for v in summ.values() if v["item"].category_id == c.id]
        value = (db.session.query(func.coalesce(func.sum(StockBalance.quantity * Batch.unit_cost), 0))
                 .select_from(StockBalance).join(Batch, Batch.id == StockBalance.batch_id)
                 .join(Item, Item.id == StockBalance.item_id).filter(Item.category_id == c.id).scalar())
        low = len([v for v in items if v["status"] in ("Menipis", "Kritis", "Habis")])
        cats.append(dict(c=c, count=len(items), value=value, low=low,
                         total_items=Item.query.filter_by(category_id=c.id).count()))
    return render_template("inventory/categories.html", cats=cats)


@bp.route("/categories/save", methods=["POST"])
@require("categories.manage", "items.manage")
def category_save():
    cid = to_int(request.form.get("id"))
    name = (request.form.get("name") or "").strip()
    code = (request.form.get("code") or "").strip().upper()
    if not name or not code:
        flash("Kode dan nama kategori wajib diisi.", "danger")
        return redirect(url_for("inventory.categories"))
    c = db.session.get(Category, cid) if cid else Category()
    dup = Category.query.filter(((Category.name == name) | (Category.code == code)))
    if cid:
        dup = dup.filter(Category.id != cid)
    if dup.first():
        flash("Kode atau nama kategori sudah digunakan.", "danger")
        return redirect(url_for("inventory.categories"))
    old = dict(name=c.name, code=c.code) if cid else None
    c.name, c.code = name, code
    c.icon = (request.form.get("icon") or "package").strip()[:40]
    c.description = (request.form.get("description") or "").strip()[:255]
    if not cid:
        db.session.add(c)
    db.session.flush()
    audit.log("UPDATE" if cid else "CREATE", "Kategori Barang", c.id, c.code, old=old, new=dict(name=name, code=code))
    db.session.commit()
    flash("Kategori disimpan.", "success")
    return redirect(url_for("inventory.categories"))


@bp.route("/categories/<int:cid>/delete", methods=["POST"])
@require("categories.manage", "items.manage")
def category_delete(cid):
    c = db.get_or_404(Category, cid)
    if Item.query.filter_by(category_id=c.id).count():
        c.active = not c.active
        flash(f"Kategori memiliki barang; status diubah menjadi {'Aktif' if c.active else 'Nonaktif'}.", "info")
    else:
        audit.log("DELETE", "Kategori Barang", c.id, c.code, old={"name": c.name})
        db.session.delete(c)
        flash("Kategori dihapus.", "success")
    db.session.commit()
    return redirect(url_for("inventory.categories"))


# ------------------------------------------------------------------ locations
@bp.route("/locations")
@require("locations.view")
def locations():
    rows = []
    for w in Warehouse.query.order_by(Warehouse.id).all():
        q = (db.session.query(func.count(func.distinct(StockBalance.item_id)), func.coalesce(func.sum(StockBalance.quantity * Batch.unit_cost), 0),
                              func.coalesce(func.sum(StockBalance.quantity), 0), func.coalesce(func.sum(StockBalance.reserved), 0),
                              func.coalesce(func.sum(StockBalance.quarantined), 0))
             .select_from(StockBalance).join(Batch, Batch.id == StockBalance.batch_id)
             .filter(StockBalance.warehouse_id == w.id, StockBalance.quantity > 0).one())
        incoming = (db.session.query(func.coalesce(func.sum(StockTransferDetail.quantity), 0))
                    .join(StockTransfer, StockTransfer.id == StockTransferDetail.transfer_id)
                    .filter(StockTransfer.dest_id == w.id, StockTransfer.status == "Dalam Perjalanan").scalar())
        rows.append(dict(w=w, kinds=q[0], value=q[1], physical=int(q[2]), reserved=int(q[3]), quarantined=int(q[4]), in_transit=int(incoming)))
    return render_template("inventory/locations.html", rows=rows)


@bp.route("/locations/save", methods=["POST"])
@require("locations.manage")
def location_save():
    wid = to_int(request.form.get("id"))
    code = (request.form.get("code") or "").strip().upper()
    name = (request.form.get("name") or "").strip()
    if not code or not name:
        flash("Kode dan nama lokasi wajib diisi.", "danger")
        return redirect(url_for("inventory.locations"))
    w = db.session.get(Warehouse, wid) if wid else Warehouse()
    dup = Warehouse.query.filter((Warehouse.code == code) | (Warehouse.name == name))
    if wid:
        dup = dup.filter(Warehouse.id != wid)
    if dup.first():
        flash("Kode atau nama lokasi sudah digunakan.", "danger")
        return redirect(url_for("inventory.locations"))
    w.code, w.name = code, name
    w.type = request.form.get("type") or "Gudang"
    w.pic_name = (request.form.get("pic_name") or "").strip()
    w.description = (request.form.get("description") or "").strip()[:255]
    w.active = request.form.get("active", "on") == "on" if wid else True
    if not wid:
        db.session.add(w)
    db.session.flush()
    audit.log("UPDATE" if wid else "CREATE", "Lokasi Penyimpanan", w.id, w.code, new=dict(name=name))
    db.session.commit()
    flash("Lokasi penyimpanan disimpan.", "success")
    return redirect(url_for("inventory.locations"))


@bp.route("/locations/<int:wid>")
@require("locations.view")
def location_detail(wid):
    w = db.get_or_404(Warehouse, wid)
    bals = (StockBalance.query.join(Batch, Batch.id == StockBalance.batch_id).join(Item, Item.id == StockBalance.item_id)
            .filter(StockBalance.warehouse_id == wid, StockBalance.quantity > 0).order_by(Item.name, Batch.expiry_date).all())
    incoming = (StockTransferDetail.query.join(StockTransfer).filter(StockTransfer.dest_id == wid, StockTransfer.status == "Dalam Perjalanan").all())
    return render_template("inventory/location_detail.html", w=w, bals=bals, incoming=incoming)
