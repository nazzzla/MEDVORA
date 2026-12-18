"""Laporan & Analytics: viewer, Excel/PDF/CSV export, print."""
import csv
import io
from datetime import timedelta

from flask import Response, abort, render_template, request, send_file
from flask_login import current_user

from ..extensions import db
from ..models import Category, Department, Item, Supplier, Warehouse
from ..permissions import has_perm, require
from ..services import audit, exporter, reports
from ..utils import fmt_date, paginate, to_date, to_int, today
from . import bp


def _filters():
    a = request.args
    s = to_date(a.get("start"), today() - timedelta(days=29))
    e = to_date(a.get("end"), today())
    if s > e:
        s, e = e, s
    return dict(start=s, end=e, category_id=to_int(a.get("category_id")) or None, warehouse_id=to_int(a.get("warehouse_id")) or None,
                supplier_id=to_int(a.get("supplier_id")) or None, department_id=to_int(a.get("department_id")) or None,
                item_id=to_int(a.get("item_id")) or None, status=a.get("status") or None)


def _guard(key):
    if key not in reports.REPORT_TITLES:
        abort(404)
    perm = "history.view" if key == "history" else "reports.view"
    if not has_perm(current_user, perm):
        abort(403)


@bp.route("/reports/<key>")
@require("reports.view", "history.view")
def report_view(key):
    _guard(key)
    f = _filters()
    data = reports.build(key, f)
    page = paginate(data["rows"], request.args.get("page"), 25)
    return render_template("inventory/report.html", key=key, data=data, page=page, f=f, titles=reports.REPORT_TITLES, args=request.args,
                           cats=Category.query.order_by(Category.name).all(), whs=Warehouse.query.all(), sups=Supplier.query.order_by(Supplier.name).all(),
                           depts=Department.query.order_by(Department.name).all(), items=Item.query.order_by(Item.name).all(),
                           print_mode=request.args.get("print") == "1")


@bp.route("/reports/<key>/export")
@require("reports.view", "history.view")
def report_export(key):
    _guard(key)
    f = _filters()
    d = reports.build(key, f)
    fmt = request.args.get("format", "xlsx")
    rows = d["rows"]
    name = f"medvora-{key}-{today():%Y%m%d}"
    audit.log("EXPORT", "Laporan", None, key, new={"format": fmt, "rows": len(rows)})
    db.session.commit()
    if fmt == "xlsx":
        buf = exporter.export_xlsx(d["title"], d["columns"], rows, money_cols=d.get("money", []), summary=d.get("summary"), period=d["period"], total_cols=d.get("totals", []))
        return send_file(buf, as_attachment=True, download_name=name + ".xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if fmt == "pdf":
        orient = "landscape" if len(d["columns"]) > 6 else "portrait"
        buf = exporter.export_pdf(d["title"], d["columns"], rows, d.get("summary"), d["period"], orient, money_cols=d.get("money", []))
        return send_file(buf, as_attachment=request.args.get("inline") != "1", download_name=name + ".pdf", mimetype="application/pdf")
    if fmt == "csv":
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(d["columns"])
        w.writerows(rows)
        return Response("﻿" + out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={name}.csv"})
    abort(400)
