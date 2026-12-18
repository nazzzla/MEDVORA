"""Security regression tests found/confirmed during the final verification phase."""
import re

import pytest
from sqlalchemy import func

from inventory import create_app
from inventory.extensions import db
from inventory.models import StockBalance, StockMovement

from .conftest import PW, _seed_minimal, issue, login, receive  # noqa: F401


@pytest.fixture()
def csrf_app(monkeypatch):
    """App with CSRF protection ENABLED (the normal runtime configuration)."""
    from config import TestingConfig
    monkeypatch.setattr(TestingConfig, "WTF_CSRF_ENABLED", True)
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        _seed_minimal()
        yield app
        db.session.remove()
        db.drop_all()


def _token(c, path="/inventory/login"):
    html = c.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html).group(1)


def test_form_post_without_csrf_rejected(csrf_app):
    c = csrf_app.test_client()
    assert c.post("/inventory/login", data={"identity": "admin", "password": PW}).status_code == 400
    assert c.post("/inventory/login", data={"identity": "admin", "password": PW, "csrf_token": _token(c)}).status_code == 302
    assert c.post("/inventory/items/new", data={"name": "x"}).status_code == 400
    assert c.post("/inventory/logout").status_code == 400


def test_api_session_post_without_csrf_is_400_not_500(csrf_app):
    c = csrf_app.test_client()
    c.post("/inventory/login", data={"identity": "unit", "password": PW, "csrf_token": _token(c)})
    r = c.post("/api/inventory/requests", json={"items": [{"item_code": "BRG-0001", "quantity": 1}]})
    assert r.status_code == 400 and r.json["error"]["code"] == "csrf_failed"


def test_logout_requires_post(client):
    login(client)
    assert client.get("/inventory/logout").status_code == 405
    assert client.get("/inventory/items").status_code == 200   # still logged in


def test_passwords_are_hashed_and_salted(app):
    from inventory.models import User
    hashes = [u.password_hash for u in User.query.all()]
    assert all(PW not in h for h in hashes) and len(set(hashes)) == len(hashes)


def test_production_requires_secret_key_and_hides_demo(monkeypatch, tmp_path):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/p.db")
    with pytest.raises(RuntimeError):
        create_app("production")
    monkeypatch.setenv("SECRET_KEY", "k" * 40)
    monkeypatch.setenv("MEDVORA_DEMO_MODE", "1")      # even if demo is requested, the production login page must not leak it
    app = create_app("production")
    assert app.config["SESSION_COOKIE_SECURE"] and app.config["SESSION_COOKIE_HTTPONLY"] and not app.config["DEBUG"]
    with app.app_context():
        db.create_all()
    assert PW not in app.test_client().get("/inventory/login", base_url="https://localhost").get_data(as_text=True)


def test_ledger_matches_balances_after_mixed_workflow(as_user, ids):
    """Balance == sum(ledger) per (item, batch, warehouse) after receipt, issue, cancel and transfer."""
    from inventory.models import StockIssue
    adm = as_user("admin")
    receive(adm, ids, ids["glove"], 60, batch="A", days=90)
    receive(adm, ids, ids["glove"], 40, batch="B", days=200)
    issue(adm, ids, ids["glove"], 70)
    adm.post(f"/inventory/issues/{StockIssue.query.one().id}/cancel", data={"reason": "uji"})
    as_user("gudang").post("/inventory/transfers/new", data={"source_id": ids["gp"], "dest_id": ids["gm"], "action": "ready", "item_id": ids["glove"], "quantity": 30})
    from inventory.models import StockTransfer
    t = StockTransfer.query.one()
    for a in ("dispatch", "receive"):
        as_user("gudang").post(f"/inventory/transfers/{t.id}/action", data={"action": a})
    ledger = {(i, b, w): n for i, b, w, n in db.session.query(
        StockMovement.item_id, StockMovement.batch_id, StockMovement.warehouse_id, func.sum(StockMovement.qty_in - StockMovement.qty_out)).group_by(
        StockMovement.item_id, StockMovement.batch_id, StockMovement.warehouse_id)}
    for b in StockBalance.query.all():
        assert b.quantity == ledger.get((b.item_id, b.batch_id, b.warehouse_id), 0) and b.quantity >= 0
    assert sum(b.quantity for b in StockBalance.query.all()) == 100
