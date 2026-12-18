from datetime import timedelta

from inventory.extensions import db
from inventory.models import Batch, StockBalance, StockMovement, StockReceipt
from inventory.utils import today

from .conftest import issue, login, receive, stock_of


def test_receipt_increases_stock_and_creates_ledger(client, ids):
    login(client)
    r = receive(client, ids, ids["glove"], 50)
    assert "dikonfirmasi" in r.get_data(as_text=True)
    assert stock_of(ids["glove"]) == 50
    mv = StockMovement.query.filter_by(item_id=ids["glove"], type="RECEIPT").one()
    assert mv.qty_in == 50 and mv.balance_after == 50


def test_draft_receipt_does_not_change_stock(client, ids):
    login(client)
    client.post("/inventory/receipts/new", data={"receipt_date": today().isoformat(), "warehouse_id": ids["gp"], "action": "draft", "item_id": ids["glove"],
                                                  "batch_no": "D1", "quantity": 10, "unit_cost": 1, "expiry_date": (today() + timedelta(days=90)).isoformat()})
    assert stock_of(ids["glove"]) == 0 and StockReceipt.query.filter_by(status="Draft").count() == 1


def test_receipt_requires_expiry_for_expiring_item(client, ids):
    login(client)
    r = receive(client, ids, ids["glove"], 5, expiry=False)
    assert "kedaluwarsa" in r.get_data(as_text=True).lower() and stock_of(ids["glove"]) == 0


def test_receipt_rejects_past_expiry_and_zero_qty(client, ids):
    login(client)
    assert "setelah tanggal penerimaan" in receive(client, ids, ids["glove"], 5, days=-3).get_data(as_text=True)
    assert "lebih dari 0" in receive(client, ids, ids["glove"], 0).get_data(as_text=True)
    assert stock_of(ids["glove"]) == 0


def test_issue_reduces_stock(client, ids):
    login(client)
    receive(client, ids, ids["glove"], 50)
    issue(client, ids, ids["glove"], 20)
    assert stock_of(ids["glove"]) == 30


def test_negative_stock_prevented(client, ids):
    login(client)
    receive(client, ids, ids["glove"], 10)
    r = issue(client, ids, ids["glove"], 11)
    assert stock_of(ids["glove"]) == 10
    assert "stok" in r.get_data(as_text=True).lower()
    assert StockMovement.query.filter_by(type="ISSUE").count() == 0


def test_fefo_allocates_earliest_expiry_first(client, ids):
    login(client)
    receive(client, ids, ids["glove"], 10, batch="LATE", days=300)
    receive(client, ids, ids["glove"], 10, batch="EARLY", days=60)
    issue(client, ids, ids["glove"], 12)
    early = Batch.query.filter_by(batch_no="EARLY").one()
    late = Batch.query.filter_by(batch_no="LATE").one()
    assert StockBalance.query.filter_by(batch_id=early.id).one().quantity == 0
    assert StockBalance.query.filter_by(batch_id=late.id).one().quantity == 8


def test_fifo_for_items_without_expiry(client, ids):
    login(client)
    receive(client, ids, ids["paper"], 5, batch="OLD", expiry=False)
    receive(client, ids, ids["paper"], 5, batch="NEW", expiry=False)
    issue(client, ids, ids["paper"], 6)
    assert StockBalance.query.join(Batch).filter(Batch.batch_no == "OLD").one().quantity == 0
    assert StockBalance.query.join(Batch).filter(Batch.batch_no == "NEW").one().quantity == 4


def test_expired_batch_cannot_be_issued(client, ids):
    login(client)
    receive(client, ids, ids["glove"], 10, batch="GOOD", days=100)
    b = Batch.query.filter_by(batch_no="GOOD").one()
    b.expiry_date = today() - timedelta(days=1)
    db.session.commit()
    issue(client, ids, ids["glove"], 1)
    assert StockMovement.query.filter_by(type="ISSUE").count() == 0 and stock_of(ids["glove"]) == 10


def test_double_confirmation_blocked(client, ids):
    login(client)
    receive(client, ids, ids["glove"], 10)
    rid = StockReceipt.query.one().id
    client.post(f"/inventory/receipts/{rid}/confirm", follow_redirects=True)
    assert stock_of(ids["glove"]) == 10


def test_cancel_confirmed_issue_restores_stock_with_reversal(client, ids):
    from inventory.models import StockIssue
    login(client)
    receive(client, ids, ids["glove"], 20)
    issue(client, ids, ids["glove"], 5)
    iid = StockIssue.query.one().id
    client.post(f"/inventory/issues/{iid}/cancel", data={"reason": "Salah input"}, follow_redirects=True)
    assert stock_of(ids["glove"]) == 20
    assert StockMovement.query.filter_by(type="REVERSAL").count() >= 1
    assert StockMovement.query.filter_by(type="ISSUE").count() == 1  # original kept (immutable ledger)


def test_cancel_receipt_blocked_if_stock_consumed(client, ids):
    login(client)
    receive(client, ids, ids["glove"], 10)
    issue(client, ids, ids["glove"], 8)
    rid = StockReceipt.query.one().id
    client.post(f"/inventory/receipts/{rid}/cancel", data={"reason": "x"}, follow_redirects=True)
    assert stock_of(ids["glove"]) == 2 and StockReceipt.query.one().status == "Confirmed"


def test_ledger_matches_balances(client, ids):
    login(client)
    receive(client, ids, ids["glove"], 40, batch="A", days=100)
    receive(client, ids, ids["glove"], 25, batch="B", days=200)
    issue(client, ids, ids["glove"], 33)
    from sqlalchemy import func
    net = db.session.query(func.sum(StockMovement.qty_in - StockMovement.qty_out)).filter_by(item_id=ids["glove"]).scalar()
    assert net == stock_of(ids["glove"]) == 32


def test_status_rules(app, client, ids):
    from inventory.services import summary
    login(client)
    s = summary.stock_summary()[ids["glove"]]
    assert s["status"] == "Habis"
    receive(client, ids, ids["glove"], 5)
    assert summary.stock_summary()[ids["glove"]]["status"] == "Kritis"   # <= safety 10
    receive(client, ids, ids["glove"], 10, batch="B2")
    assert summary.stock_summary()[ids["glove"]]["status"] == "Menipis"  # <= min 20
    receive(client, ids, ids["glove"], 30, batch="B3")
    assert summary.stock_summary()[ids["glove"]]["status"] == "Aman"
    receive(client, ids, ids["glove"], 80, batch="B4")
    assert summary.stock_summary()[ids["glove"]]["status"] == "Overstock"
