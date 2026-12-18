from datetime import datetime

from flask import current_app, request
from flask_login import current_user
from sqlalchemy import text

from .. import __version__
from ..extensions import db
from ..models import (Batch, Category, Department, InventoryRequest, InventoryRequestDetail, Item, StockBalance, Warehouse)
from ..services import audit, insights, summary
from ..services import workflow as W
from ..services.numbering import next_number
from ..services.stock import StockError
from ..utils import to_date, to_int, today
from . import api_auth, api_bp, err, ok


def item_dict(it, s=None):
    d = dict(id=it.id, code=it.code, name=it.name, category=it.category.name, category_id=it.category_id, kind=it.kind, brand=it.brand,
             unit=it.unit, unit_price=float(it.unit_price), min_stock=it.min_stock, max_stock=it.max_stock, safety_stock=it.safety_stock,
             supplier=it.supplier.name if it.supplier else None, status=it.status, barcode=it.barcode, has_expiry=it.has_expiry)
    if s:
        d["stock"] = dict(physical=s["P"], available=s["A"], quarantined=s["Q"], expired=s["E"], reserved=s["R"], status=s["status"])
    return d


@api_bp.route("/health")
def health():
    """Public liveness probe. HTTP 200 when the app and its database respond, 503 otherwise."""
    try:
        db.session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # pragma: no cover
        db_ok = False
    body = dict(module="MEDVORA", version=__version__, status="ok" if db_ok else "degraded", database="connected" if db_ok else "error",
                environment=current_app.config.get("ENV_NAME"), timestamp=datetime.now().isoformat(timespec="seconds"))
    return ok(body, 200 if db_ok else 503)


@api_bp.route("/summary")
@api_auth("dashboard.view")
def api_summary():
    k = summary.dashboard_kpis()
    return ok(dict(total_items=k["total_items"], total_value=float(k["total_value"]), locations=k["total_locations"],
                   low_stock=k["low"], critical_stock=k["critical"], out_of_stock=k["out"], near_expiry_batches=k["near_expiry"],
                   expired_batches=k["expired_batches"], pending_requests=k["pending_requests"], active_purchase_orders=k["active_po"],
                   late_purchase_orders=k["late_po"], stock_status=k["counts"]))


@api_bp.route("/items")
@api_auth("items.view")
def api_items():
    a = request.args
    q = Item.query
    if a.get("q"):
        like = f"%{a['q'].strip()}%"
        q = q.filter((Item.name.ilike(like)) | (Item.code.ilike(like)) | (Item.barcode.ilike(like)))
    if a.get("category_id"):
        q = q.filter_by(category_id=to_int(a["category_id"]))
    if a.get("status") in ("Aktif", "Nonaktif"):
        q = q.filter_by(status=a["status"])
    page, per = max(1, to_int(a.get("page"), 1)), min(100, max(1, to_int(a.get("per_page"), 25)))
    total = q.count()
    summ = summary.stock_summary(only_active=False)
    rows = q.order_by(Item.name).limit(per).offset((page - 1) * per).all()
    return ok([item_dict(i, summ.get(i.id)) for i in rows], page=page, per_page=per, total=total)


@api_bp.route("/items/<int:item_id>")
@api_auth("items.view")
def api_item(item_id):
    it = db.session.get(Item, item_id)
    if not it:
        return err("not_found", f"Barang dengan id {item_id} tidak ditemukan.", 404)
    s = summary.stock_summary(only_active=False).get(it.id)
    d = item_dict(it, s)
    d["batches"] = [dict(batch_no=b.batch.batch_no, warehouse=b.warehouse.name, quantity=b.quantity, available=b.available,
                         expiry_date=b.batch.expiry_date.isoformat() if b.batch.expiry_date else None, expiry_status=b.batch.expiry_class())
                    for b in StockBalance.query.filter_by(item_id=it.id).filter(StockBalance.quantity > 0).all()]
    return ok(d)


@api_bp.route("/categories")
@api_auth("categories.view")
def api_categories():
    return ok([dict(id=c.id, code=c.code, name=c.name, description=c.description, active=c.active, item_count=Item.query.filter_by(category_id=c.id).count())
               for c in Category.query.order_by(Category.name)])


@api_bp.route("/warehouses")
@api_auth("stock.view")
def api_warehouses():
    return ok([dict(id=w.id, code=w.code, name=w.name, type=w.type, pic=w.pic_name, active=w.active,
                    inventory_value=float(summary.inventory_value(w.id))) for w in Warehouse.query.order_by(Warehouse.id)])


@api_bp.route("/stock")
@api_auth("stock.view")
def api_stock():
    a = request.args
    wid = to_int(a.get("warehouse_id")) or None
    scope = summary.stock_summary(wid)
    hosp = summary.stock_summary()
    rows = []
    for iid, s in scope.items():
        if a.get("item_id") and iid != to_int(a["item_id"]):
            continue
        if a.get("status") and hosp[iid]["status"] != a["status"]:
            continue
        if wid and s["P"] == 0:
            continue
        rows.append(dict(item_id=iid, code=s["item"].code, name=s["item"].name, unit=s["item"].unit, physical=s["P"], available=s["A"],
                         quarantined=s["Q"], expired=s["E"], reserved=s["R"], min_stock=s["item"].min_stock, max_stock=s["item"].max_stock,
                         status=hosp[iid]["status"]))
    return ok(rows, count=len(rows), warehouse_id=wid)


@api_bp.route("/alerts")
@api_auth("dashboard.view")
def api_alerts():
    cards, _, _ = insights.build_insights()
    return ok([dict(priority=c["priority"], type=c["kind"], title=c["title"], explanation=c["explanation"], action=c["action"],
                    item_code=c["item"].code if c["item"] else None, recommended_qty=c["qty"]) for c in cards],
              count=len(cards), generated_by="rule-based (non-ML) MEDVORA Insights")


def _req_dict(r):
    return dict(id=r.id, number=r.number, date=r.request_date.isoformat(), department=r.department.name, priority=r.priority, status=r.status,
                notes=r.notes, items=[dict(item_code=d.item.code, item=d.item.name, unit=d.item.unit, requested=d.requested_qty,
                                           approved=d.approved_qty, fulfilled=d.fulfilled_qty) for d in r.details])


@api_bp.route("/requests", methods=["GET"])
@api_auth("requests.view")
def api_requests():
    a = request.args
    q = InventoryRequest.query
    if a.get("status"):
        q = q.filter_by(status=a["status"])
    if a.get("department_id"):
        q = q.filter_by(department_id=to_int(a["department_id"]))
    if not getattr(request, "api_key_auth", False) and current_user.role.key == "unit":
        q = q.filter_by(department_id=current_user.department_id)
    page, per = max(1, to_int(a.get("page"), 1)), min(100, max(1, to_int(a.get("per_page"), 25)))
    total = q.count()
    rows = q.order_by(InventoryRequest.id.desc()).limit(per).offset((page - 1) * per).all()
    return ok([_req_dict(r) for r in rows], page=page, per_page=per, total=total)


@api_bp.route("/requests", methods=["POST"])
@api_auth("requests.create")
def api_create_request():
    """Body: {department_id|department_code, priority?, notes?, submit?, items:[{item_id|item_code, quantity}]}"""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return err("invalid_body", "Body harus berupa JSON object.", 400)
    details = {}
    dept = None
    if not getattr(request, "api_key_auth", False) and current_user.role.key == "unit":
        dept = db.session.get(Department, current_user.department_id)
    elif body.get("department_id"):
        dept = db.session.get(Department, to_int(body["department_id"]))
    elif body.get("department_code"):
        dept = Department.query.filter_by(code=str(body["department_code"]).upper()).first()
    if not dept:
        details["department"] = "Unit tidak ditemukan (department_id atau department_code)."
    items = body.get("items")
    lines = []
    if not isinstance(items, list) or not items:
        details["items"] = "Minimal satu barang diperlukan."
    else:
        seen = set()
        for i, ln in enumerate(items):
            it = db.session.get(Item, to_int(ln.get("item_id"))) if ln.get("item_id") else Item.query.filter_by(code=str(ln.get("item_code", ""))).first()
            qty = to_int(ln.get("quantity"))
            if not it or it.status != "Aktif":
                details[f"items[{i}]"] = "Barang tidak ditemukan atau nonaktif."
            elif qty <= 0:
                details[f"items[{i}].quantity"] = "Jumlah harus lebih dari 0."
            elif it.id in seen:
                details[f"items[{i}]"] = "Barang duplikat."
            else:
                seen.add(it.id)
                lines.append((it, qty))
    prio = body.get("priority", "Normal")
    if prio not in ("Rendah", "Normal", "Tinggi", "Urgen"):
        details["priority"] = "Prioritas harus Rendah, Normal, Tinggi, atau Urgen."
    if details:
        return err("validation_error", "Data permintaan tidak valid.", 422, details)
    req = InventoryRequest(number=next_number("REQ", InventoryRequest), department_id=dept.id, priority=prio, request_date=today(),
                           requester_id=None if getattr(request, "api_key_auth", False) else current_user.id,
                           notes=(str(body.get("notes") or "")[:255] or None) or ("Dibuat melalui API" if getattr(request, "api_key_auth", False) else None),
                           status="Draft")
    for it, q in lines:
        req.details.append(InventoryRequestDetail(item_id=it.id, requested_qty=q))
    db.session.add(req)
    db.session.flush()
    audit.log("CREATE", "Permintaan Barang", req.id, req.number, new={"via": "api", "lines": len(lines)})
    if body.get("submit"):
        try:
            W.submit_request(req, None if getattr(request, "api_key_auth", False) else current_user)
        except StockError as e:  # pragma: no cover
            db.session.rollback()
            return err("workflow_error", str(e), 409)
    db.session.commit()
    return ok(_req_dict(req), 201)


@api_bp.errorhandler(404)
def api_404(e):
    return err("not_found", "Endpoint tidak ditemukan.", 404)
