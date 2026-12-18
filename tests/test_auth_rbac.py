import pytest

from .conftest import PW, login


def test_login_page_renders(client):
    r = client.get("/inventory/login")
    assert r.status_code == 200 and "MEDVORA" in r.get_data(as_text=True)


def test_login_success_and_wrong_password(client):
    assert client.post("/inventory/login", data={"identity": "admin", "password": "salah"}).status_code == 200
    r = client.post("/inventory/login", data={"identity": "admin", "password": PW})
    assert r.status_code == 302


def test_protected_page_redirects_to_login(client):
    r = client.get("/inventory/items")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_logout(client):
    login(client)
    client.post("/inventory/logout")
    assert client.get("/inventory/items").status_code == 302


def test_open_redirect_blocked(client):
    r = client.post("/inventory/login?next=https://evil.example", data={"identity": "admin", "password": PW})
    assert "evil.example" not in r.headers["Location"]


@pytest.mark.parametrize("role,path,expected", [
    ("manajemen", "/inventory/", 200), ("manajemen", "/inventory/insights", 200), ("manajemen", "/inventory/users", 403),
    ("manajemen", "/inventory/receipts/new", 403), ("unit", "/inventory/users", 403), ("unit", "/inventory/audit", 403),
    ("unit", "/inventory/receipts", 403), ("unit", "/inventory/requests/new", 200), ("unit", "/inventory/procurement/po", 403),
    ("gudang", "/inventory/issues/new", 200), ("gudang", "/inventory/procurement/po/new", 403), ("pengadaan", "/inventory/procurement/po/new", 200),
    ("pengadaan", "/inventory/issues/new", 403), ("kepala", "/inventory/audit", 403), ("admin", "/inventory/audit", 200),
    ("admin", "/inventory/users", 200), ("admin", "/inventory/integration", 200), ("gudang", "/inventory/settings", 403),
])
def test_role_access_matrix(as_user, role, path, expected):
    assert as_user(role).get(path).status_code == expected


def test_nav_hides_forbidden_menus(as_user):
    html = as_user("unit").get("/inventory/").get_data(as_text=True)
    assert "Manajemen Pengguna" not in html and "Audit Log" not in html and "Permintaan Barang" in html


def test_api_requires_auth(client):
    assert client.get("/api/inventory/items").status_code == 401
    assert client.get("/api/inventory/health").status_code == 200


def test_user_cannot_see_other_department_request(as_user, app, ids):
    from inventory.extensions import db
    from inventory.models import InventoryRequest
    r = InventoryRequest(number="REQ-T-1", department_id=ids["igd"], status="Draft")
    db.session.add(r)
    db.session.commit()
    assert as_user("unit").get(f"/inventory/requests/{r.id}").status_code == 403
