"""Test fixtures: isolated in-memory database with a small, deterministic dataset."""
from datetime import timedelta

import pytest

from inventory import create_app
from inventory.extensions import db
from inventory.models import Category, Department, Item, Role, Supplier, User, Warehouse
from inventory.permissions import DEMO_PASSWORD, ROLE_DEFS
from inventory.utils import today

PW = DEMO_PASSWORD


@pytest.fixture(autouse=True)
def _fast_hash(monkeypatch):
    """Cheap password hashing for tests only (production keeps werkzeug's default)."""
    from inventory.models import core
    from werkzeug.security import generate_password_hash as g
    monkeypatch.setattr(core, "generate_password_hash", lambda pw: g(pw, method="pbkdf2:sha256:1000"))


@pytest.fixture()
def app():
    app = create_app("testing")

    @app.before_request
    def _reset_login_cache():
        # The fixture keeps one app context open, so Flask-Login's per-request cache
        # on `g` would leak the previous request's user between test clients.
        from flask import g
        g.pop("_login_user", None)

    with app.app_context():
        db.create_all()
        _seed_minimal()
        yield app
        db.session.remove()
        db.drop_all()


def _seed_minimal():
    for key, name, desc in ROLE_DEFS:
        db.session.add(Role(key=key, name=name, description=desc))
    gp = Warehouse(code="GP", name="Gudang Pusat", type="Gudang")
    gm = Warehouse(code="GM", name="Gudang Medis", type="Gudang")
    icu_w = Warehouse(code="UICU", name="Penyimpanan ICU", type="Unit Pelayanan")
    db.session.add_all([gp, gm, icu_w])
    db.session.flush()
    icu = Department(code="ICU", name="ICU", warehouse_id=icu_w.id)
    igd = Department(code="IGD", name="IGD", warehouse_id=gm.id)
    db.session.add_all([icu, igd])
    cat = Category(code="BMHP", name="BMHP")
    sup = Supplier(code="SUP-001", name="PT Uji", lead_time_days=5)
    db.session.add_all([cat, sup])
    db.session.flush()
    db.session.add_all([
        Item(code="BRG-0001", name="Sarung Tangan", category_id=cat.id, unit="Box", unit_price=50000, min_stock=20, safety_stock=10,
             max_stock=100, has_expiry=True, supplier_id=sup.id, barcode="8990000001"),
        Item(code="BRG-0002", name="Kertas HVS", category_id=cat.id, unit="Rim", unit_price=60000, min_stock=5, safety_stock=2,
             max_stock=30, has_expiry=False, supplier_id=sup.id, barcode="8990000002", kind="Nonmedis"),
    ])
    roles = {r.key: r for r in Role.query.all()}
    for key, dept in [("admin", None), ("gudang", None), ("pengadaan", None), ("unit", icu), ("kepala", None), ("manajemen", None)]:
        u = User(username=key, email=f"{key}@medvora.test", full_name=f"User {key}", role_id=roles[key].id,
                 department_id=dept.id if dept else None)
        u.set_password(PW)
        db.session.add(u)
    db.session.commit()


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, username="admin"):
    r = client.post("/inventory/login", data={"identity": username, "password": PW}, follow_redirects=False)
    assert r.status_code == 302, r.data[:200]
    return client


@pytest.fixture()
def as_user(app):
    def _login(role):
        c = app.test_client()
        return login(c, role)
    return _login


@pytest.fixture()
def ids(app):
    return dict(gp=Warehouse.query.filter_by(code="GP").one().id, gm=Warehouse.query.filter_by(code="GM").one().id,
                uicu=Warehouse.query.filter_by(code="UICU").one().id,
                glove=Item.query.filter_by(code="BRG-0001").one().id, paper=Item.query.filter_by(code="BRG-0002").one().id,
                sup=Supplier.query.first().id, icu=Department.query.filter_by(code="ICU").one().id,
                igd=Department.query.filter_by(code="IGD").one().id)


def receive(client, ids, item, qty, batch="B1", days=200, wh=None, cost=50000, expiry=True):
    """Create + confirm a receipt through the HTTP route."""
    data = {"receipt_date": today().isoformat(), "warehouse_id": wh or ids["gp"], "supplier_id": ids["sup"], "action": "confirm",
            "item_id": item, "batch_no": batch, "quantity": qty, "unit_cost": cost,
            "expiry_date": (today() + timedelta(days=days)).isoformat() if expiry else "", "condition": "Baik"}
    return client.post("/inventory/receipts/new", data=data, follow_redirects=True)


def issue(client, ids, item, qty, wh=None, dept=None):
    data = {"issue_date": today().isoformat(), "warehouse_id": wh or ids["gp"], "purpose": "Pemakaian Unit",
            "department_id": dept or ids["icu"], "action": "confirm", "item_id": item, "quantity": qty}
    return client.post("/inventory/issues/new", data=data, follow_redirects=True)


def stock_of(item_id, wh_id=None):
    from inventory.models import StockBalance
    q = StockBalance.query.filter_by(item_id=item_id)
    if wh_id:
        q = q.filter_by(warehouse_id=wh_id)
    return sum(b.quantity for b in q.all())
