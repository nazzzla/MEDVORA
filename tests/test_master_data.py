from inventory.extensions import db
from inventory.models import Item

from .conftest import login


def _form(**o):
    d = dict(name="Masker Bedah", category_id=1, kind="Medis", unit="Box", unit_price="40000", min_stock="10", safety_stock="5", max_stock="50", has_expiry="on")
    d.update(o)
    return d


def test_item_create_generates_code_and_barcode(client):
    login(client)
    r = client.post("/inventory/items/new", data=_form(), follow_redirects=True)
    assert r.status_code == 200
    it = Item.query.filter_by(name="Masker Bedah").one()
    assert it.code.startswith("BRG-") and it.barcode


def test_item_validation_rules(client):
    login(client)
    r = client.post("/inventory/items/new", data=_form(name=""))
    assert "Nama barang wajib" in r.get_data(as_text=True)
    r = client.post("/inventory/items/new", data=_form(min_stock="10", safety_stock="20"))
    assert "safety stock" in r.get_data(as_text=True).lower()
    r = client.post("/inventory/items/new", data=_form(unit_price="-5"))
    assert "negatif" in r.get_data(as_text=True)
    assert Item.query.filter_by(name="Masker Bedah").count() == 0


def test_duplicate_barcode_rejected(client):
    login(client)
    r = client.post("/inventory/items/new", data=_form(barcode="8990000001"))
    assert "Barcode sudah dipakai" in r.get_data(as_text=True)


def test_item_edit_and_deactivate(client, ids):
    login(client)
    client.post(f"/inventory/items/{ids['paper']}/edit", data=_form(name="HVS Baru", category_id=1, kind="Nonmedis", unit="Rim"), follow_redirects=True)
    assert db.session.get(Item, ids["paper"]).name == "HVS Baru"
    client.post(f"/inventory/items/{ids['paper']}/toggle")
    assert db.session.get(Item, ids["paper"]).status == "Nonaktif"


def test_cannot_deactivate_item_with_stock(client, ids):
    from .conftest import receive
    login(client)
    receive(client, ids, ids["paper"], 5, expiry=False)
    client.post(f"/inventory/items/{ids['paper']}/toggle")
    assert db.session.get(Item, ids["paper"]).status == "Aktif"


def test_supplier_crud(client):
    from inventory.models import Supplier
    login(client)
    client.post("/inventory/suppliers/save", data={"name": "CV Baru", "lead_time_days": "9", "status": "Aktif"}, follow_redirects=True)
    s = Supplier.query.filter_by(name="CV Baru").one()
    assert s.code.startswith("SUP-") and s.lead_time_days == 9
    r = client.post("/inventory/suppliers/save", data={"name": "cv baru", "lead_time_days": "9"}, follow_redirects=True)
    assert "sudah terdaftar" in r.get_data(as_text=True)


def test_category_and_location_save(client):
    from inventory.models import Category, Warehouse
    login(client)
    client.post("/inventory/categories/save", data={"code": "XX", "name": "Kategori X"})
    client.post("/inventory/locations/save", data={"code": "LX", "name": "Lokasi X", "type": "Gudang"})
    assert Category.query.filter_by(code="XX").count() == 1 and Warehouse.query.filter_by(code="LX").count() == 1


def test_item_search_filter(client):
    login(client)
    html = client.get("/inventory/items?q=Sarung").get_data(as_text=True)
    assert "Sarung Tangan" in html and "Kertas HVS" not in html


def test_barcode_lookup(client):
    login(client)
    assert client.get("/inventory/items/lookup?code=8990000001").status_code == 200
    assert client.get("/inventory/items/lookup?code=000").status_code == 404
    assert client.get("/inventory/items/1/barcode.svg").status_code == 200
