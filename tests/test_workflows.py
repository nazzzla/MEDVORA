from datetime import timedelta

from inventory.extensions import db
from inventory.models import (InventoryRequest, PurchaseOrder, PurchaseRequest, StockOpname, StockReturn, StockTransfer, StockBalance)
from inventory.services import summary
from inventory.utils import today

from .conftest import issue, login, receive, stock_of


def _make_request(client, ids, qty=10, dept=None):
    client.post("/inventory/requests/new", data={"department_id": dept or ids["icu"], "priority": "Normal", "action": "submit",
                                                 "item_id": ids["glove"], "quantity": qty}, follow_redirects=True)
    return InventoryRequest.query.order_by(InventoryRequest.id.desc()).first()


def test_request_full_flow_approval_does_not_deduct_stock(as_user, app, ids):
    adm = as_user("admin")
    receive(adm, ids, ids["glove"], 100, wh=ids["gm"])
    unit = as_user("unit")
    req = _make_request(unit, ids, 10)
    assert req.status == "Diajukan"
    as_user("kepala").post(f"/inventory/requests/{req.id}/action", data={"action": "approve", f"approved_{req.details[0].id}": 8})
    db.session.refresh(req)
    assert req.status == "Disetujui" and req.details[0].approved_qty == 8
    assert stock_of(ids["glove"], ids["gm"]) == 100                      # approval never deducts stock
    gd = as_user("gudang")
    gd.post(f"/inventory/requests/{req.id}/action", data={"action": "process", "source_id": ids["gm"]})
    db.session.refresh(req)
    assert req.status == "Diproses" and stock_of(ids["glove"], ids["gm"]) == 100   # reserved only
    gd.post(f"/inventory/requests/{req.id}/action", data={"action": "dispatch"})
    assert stock_of(ids["glove"], ids["gm"]) == 92 and stock_of(ids["glove"], ids["uicu"]) == 0   # in transit
    assert summary.in_transit_value() > 0
    unit.post(f"/inventory/requests/{req.id}/action", data={"action": "receive"})
    assert stock_of(ids["glove"], ids["uicu"]) == 8 and stock_of(ids["glove"]) == 100   # conserved, no duplication


def test_request_rejection_requires_reason_and_keeps_stock(as_user, ids):
    receive(as_user("admin"), ids, ids["glove"], 20, wh=ids["gm"])
    req = _make_request(as_user("unit"), ids, 5)
    as_user("kepala").post(f"/inventory/requests/{req.id}/action", data={"action": "reject", "reason": ""}, follow_redirects=True)
    db.session.refresh(req)
    assert req.status == "Diajukan"
    as_user("kepala").post(f"/inventory/requests/{req.id}/action", data={"action": "reject", "reason": "Tidak sesuai kebutuhan"})
    db.session.refresh(req)
    assert req.status == "Ditolak" and stock_of(ids["glove"]) == 20


def test_unit_cannot_approve(as_user, ids):
    req = _make_request(as_user("unit"), ids, 5)
    assert as_user("unit").post(f"/inventory/requests/{req.id}/action", data={"action": "approve"}).status_code == 403


def test_request_cannot_be_processed_beyond_stock(as_user, ids):
    receive(as_user("admin"), ids, ids["glove"], 5, wh=ids["gm"])
    req = _make_request(as_user("unit"), ids, 50)
    as_user("kepala").post(f"/inventory/requests/{req.id}/action", data={"action": "approve", f"approved_{req.details[0].id}": 50})
    as_user("gudang").post(f"/inventory/requests/{req.id}/action", data={"action": "process", "source_id": ids["gm"]}, follow_redirects=True)
    # partial fulfilment is clamped to what is available; reserved can never exceed physical
    for b in StockBalance.query.all():
        assert b.reserved <= b.quantity and b.quantity >= 0


def test_manual_transfer_no_double_counting(as_user, ids):
    adm = as_user("admin")
    receive(adm, ids, ids["glove"], 30)
    r = as_user("gudang").post("/inventory/transfers/new", data={"source_id": ids["gp"], "dest_id": ids["gm"], "action": "ready", "item_id": ids["glove"], "quantity": 12})
    t = StockTransfer.query.one()
    assert t.status == "Siap Dikirim" and stock_of(ids["glove"]) == 30
    as_user("gudang").post(f"/inventory/transfers/{t.id}/action", data={"action": "dispatch"})
    assert stock_of(ids["glove"]) == 18
    as_user("gudang").post(f"/inventory/transfers/{t.id}/action", data={"action": "receive"})
    assert stock_of(ids["glove"]) == 30 and stock_of(ids["glove"], ids["gm"]) == 12
    as_user("gudang").post(f"/inventory/transfers/{t.id}/action", data={"action": "receive"})   # repeat
    assert stock_of(ids["glove"]) == 30


def test_transfer_same_location_rejected(as_user, ids):
    receive(as_user("admin"), ids, ids["glove"], 10)
    as_user("gudang").post("/inventory/transfers/new", data={"source_id": ids["gp"], "dest_id": ids["gp"], "action": "ready", "item_id": ids["glove"], "quantity": 1}, follow_redirects=True)
    assert StockTransfer.query.count() == 0


def test_transfer_exceeding_stock_fails(as_user, ids):
    receive(as_user("admin"), ids, ids["glove"], 5)
    as_user("gudang").post("/inventory/transfers/new", data={"source_id": ids["gp"], "dest_id": ids["gm"], "action": "ready", "item_id": ids["glove"], "quantity": 9}, follow_redirects=True)
    t = StockTransfer.query.first()
    assert t is None or t.status == "Draft"


def test_cancel_transfer_releases_reservation(as_user, ids):
    receive(as_user("admin"), ids, ids["glove"], 20)
    g = as_user("gudang")
    g.post("/inventory/transfers/new", data={"source_id": ids["gp"], "dest_id": ids["gm"], "action": "ready", "item_id": ids["glove"], "quantity": 20})
    t = StockTransfer.query.one()
    assert sum(b.reserved for b in StockBalance.query.all()) == 20
    g.post(f"/inventory/transfers/{t.id}/action", data={"action": "cancel", "reason": "batal"})
    assert sum(b.reserved for b in StockBalance.query.all()) == 0 and stock_of(ids["glove"]) == 20


def _po(client, ids, qty=50, submit=True):
    client.post("/inventory/procurement/po/new", data={"supplier_id": ids["sup"], "action": "submit" if submit else "draft", "item_id": ids["glove"], "quantity": qty, "unit_price": 50000})
    return PurchaseOrder.query.order_by(PurchaseOrder.id.desc()).first()


def test_po_workflow_and_partial_receipt(as_user, ids):
    po = _po(as_user("pengadaan"), ids, 50)
    assert po.status == "Pending Approval" and stock_of(ids["glove"]) == 0
    as_user("kepala").post(f"/inventory/procurement/po/{po.id}/action", data={"action": "approve"})
    as_user("pengadaan").post(f"/inventory/procurement/po/{po.id}/action", data={"action": "order"})
    db.session.refresh(po)
    assert po.status == "Ordered" and stock_of(ids["glove"]) == 0       # PO never adds stock
    pg = as_user("pengadaan")
    pg.post("/inventory/receipts/new", data={"receipt_date": today().isoformat(), "warehouse_id": ids["gp"], "po_id": po.id, "supplier_id": ids["sup"], "action": "confirm",
                                             "item_id": ids["glove"], "batch_no": "P1", "quantity": 20, "unit_cost": 50000, "expiry_date": (today() + timedelta(days=120)).isoformat()})
    db.session.refresh(po)
    assert po.status == "Partially Received" and po.details[0].received_qty == 20 and stock_of(ids["glove"]) == 20
    pg.post("/inventory/receipts/new", data={"receipt_date": today().isoformat(), "warehouse_id": ids["gp"], "po_id": po.id, "supplier_id": ids["sup"], "action": "confirm",
                                             "item_id": ids["glove"], "batch_no": "P2", "quantity": 30, "unit_cost": 50000, "expiry_date": (today() + timedelta(days=120)).isoformat()})
    db.session.refresh(po)
    assert po.status == "Received" and stock_of(ids["glove"]) == 50


def test_po_over_receipt_blocked(as_user, ids):
    po = _po(as_user("pengadaan"), ids, 10)
    as_user("kepala").post(f"/inventory/procurement/po/{po.id}/action", data={"action": "approve"})
    as_user("pengadaan").post(f"/inventory/procurement/po/{po.id}/action", data={"action": "order"})
    as_user("pengadaan").post("/inventory/receipts/new", data={"receipt_date": today().isoformat(), "warehouse_id": ids["gp"], "po_id": po.id, "action": "confirm",
                                                               "item_id": ids["glove"], "batch_no": "X", "quantity": 11, "unit_cost": 1, "expiry_date": (today() + timedelta(days=90)).isoformat()})
    assert stock_of(ids["glove"]) == 0


def test_receipt_against_unapproved_po_blocked(as_user, ids):
    po = _po(as_user("pengadaan"), ids, 10)
    as_user("pengadaan").post("/inventory/receipts/new", data={"receipt_date": today().isoformat(), "warehouse_id": ids["gp"], "po_id": po.id, "action": "confirm",
                                                               "item_id": ids["glove"], "batch_no": "X", "quantity": 5, "unit_cost": 1, "expiry_date": (today() + timedelta(days=90)).isoformat()})
    assert stock_of(ids["glove"]) == 0


def test_pr_to_po_conversion(as_user, ids):
    pg = as_user("pengadaan")
    pg.post("/inventory/procurement/pr/new", data={"reason": "Stok menipis", "priority": "Normal", "action": "submit", "item_id": ids["glove"], "quantity": 40, "est_unit_cost": 50000})
    pr = PurchaseRequest.query.one()
    assert pr.status == "Pending Approval"
    as_user("kepala").post(f"/inventory/procurement/pr/{pr.id}/action", data={"action": "approve"})
    pg.post(f"/inventory/procurement/pr/{pr.id}/action", data={"action": "convert", "supplier_id": ids["sup"]})
    db.session.refresh(pr)
    assert pr.status == "Converted" and PurchaseOrder.query.filter_by(pr_id=pr.id).count() == 1


def _opname(client, ids, physical, reason="Selisih hitung"):
    bal = StockBalance.query.filter(StockBalance.quantity > 0).first()
    client.post("/inventory/opname/new", data={"warehouse_id": ids["gp"], "bal_id": bal.id, f"system_{bal.id}": bal.quantity,
                                               f"physical_{bal.id}": physical, f"reason_{bal.id}": reason, "action": "submit"})
    return bal, StockOpname.query.order_by(StockOpname.id.desc()).first()


def test_opname_requires_reason_and_approval_before_adjustment(as_user, ids):
    receive(as_user("admin"), ids, ids["glove"], 30)
    g = as_user("gudang")
    bal, op = _opname(g, ids, 25, reason="")
    assert op is None                                                     # no reason for variance -> rejected
    bal, op = _opname(g, ids, 25)
    assert op.status == "Menunggu Persetujuan" and stock_of(ids["glove"]) == 30   # unchanged until approved & posted
    k = as_user("kepala")
    k.post(f"/inventory/opname/{op.id}/action", data={"action": "approve"})
    assert stock_of(ids["glove"]) == 30
    k.post(f"/inventory/opname/{op.id}/action", data={"action": "apply"})
    db.session.refresh(op)
    assert op.status == "Selesai" and stock_of(ids["glove"]) == 25
    k.post(f"/inventory/opname/{op.id}/action", data={"action": "apply"})  # cannot post twice
    assert stock_of(ids["glove"]) == 25


def test_gudang_cannot_approve_opname(as_user, ids):
    receive(as_user("admin"), ids, ids["glove"], 30)
    _, op = _opname(as_user("gudang"), ids, 20)
    assert as_user("gudang").post(f"/inventory/opname/{op.id}/action", data={"action": "approve"}).status_code == 403


def test_return_to_supplier_reduces_stock(as_user, ids):
    from inventory.models import Batch
    receive(as_user("admin"), ids, ids["glove"], 20)
    b = Batch.query.one()
    as_user("gudang").post("/inventory/returns/new", data={"type": "Retur ke Supplier", "reason_type": "Rusak", "warehouse_id": ids["gp"], "supplier_id": ids["sup"],
                                                          "action": "process", "item_id": ids["glove"], "batch_id": b.id, "quantity": 4, "condition": "Rusak"})
    assert StockReturn.query.one().status == "Selesai" and stock_of(ids["glove"]) == 16


def test_return_from_unit_expired_not_restocked_as_usable(as_user, ids):
    from inventory.models import Batch
    receive(as_user("admin"), ids, ids["glove"], 20)
    b = Batch.query.one()
    b.expiry_date = today() - timedelta(days=2)
    db.session.commit()
    as_user("gudang").post("/inventory/returns/new", data={"type": "Retur dari Unit", "reason_type": "Kedaluwarsa", "warehouse_id": ids["gp"], "department_id": ids["icu"],
                                                          "action": "process", "item_id": ids["glove"], "batch_id": b.id, "quantity": 3, "condition": "Kedaluwarsa"}, follow_redirects=True)
    assert summary.stock_summary()[ids["glove"]]["A"] == 0       # expired stock is never available


def test_quarantine_blocks_issue_and_release_restores(as_user, ids):
    adm = as_user("admin")
    receive(adm, ids, ids["glove"], 10)
    bal = StockBalance.query.one()
    k = as_user("kepala")
    k.post("/inventory/expiry/action", data={"action": "quarantine", "balance_id": bal.id, "quantity": 10, "note": "Uji mutu"})
    db.session.refresh(bal)
    assert bal.quarantined == 10 and summary.stock_summary()[ids["glove"]]["status"] == "Karantina"
    issue(adm, ids, ids["glove"], 1)
    assert stock_of(ids["glove"]) == 10
    k.post("/inventory/expiry/action", data={"action": "release", "balance_id": bal.id, "quantity": 10})
    db.session.refresh(bal)
    assert bal.quarantined == 0 and summary.stock_summary()[ids["glove"]]["A"] == 10


def test_only_kepala_can_dispose(as_user, ids):
    receive(as_user("admin"), ids, ids["glove"], 10)
    bal = StockBalance.query.one()
    as_user("kepala").post("/inventory/expiry/action", data={"action": "quarantine", "balance_id": bal.id, "quantity": 10})
    assert as_user("gudang").post("/inventory/expiry/action", data={"action": "dispose", "balance_id": bal.id, "quantity": 5}).status_code in (302, 403)
    assert stock_of(ids["glove"]) == 10
    as_user("kepala").post("/inventory/expiry/action", data={"action": "dispose", "balance_id": bal.id, "quantity": 5})
    assert stock_of(ids["glove"]) == 5


def test_expiry_classification(app):
    from inventory.services.summary import classify_days
    assert [classify_days(d) for d in (-1, 0, 1, 30, 31, 90, 91)] == ["Kedaluwarsa", "Kedaluwarsa", "Peringatan", "Peringatan", "Perhatian", "Perhatian", "Aman"]
