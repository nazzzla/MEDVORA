import io
from datetime import timedelta

from inventory.models import InventoryRequest, Notification
from inventory.services import insights, notifications, summary
from inventory.utils import today

from .conftest import PW, issue, login, receive


def _dated(client, ids, path, extra, days_ago):
    d = (today() - timedelta(days=days_ago)).isoformat()
    return client.post(path, data={**extra, "receipt_date": d, "issue_date": d}, follow_redirects=True)


def _history(client, ids, qty_in=200, per_issue=5, n=5, span=12):
    _dated(client, ids, "/inventory/receipts/new", {"warehouse_id": ids["gp"], "supplier_id": ids["sup"], "action": "confirm", "item_id": ids["glove"],
                                                    "batch_no": "H1", "quantity": qty_in, "unit_cost": 50000,
                                                    "expiry_date": (today() + timedelta(days=300)).isoformat()}, span + 2)
    for i in range(n):
        _dated(client, ids, "/inventory/issues/new", {"warehouse_id": ids["gp"], "purpose": "Pemakaian Unit", "department_id": ids["icu"], "action": "confirm",
                                                      "item_id": ids["glove"], "quantity": per_issue}, span - i * 2)


def test_insights_adc_rop_and_recommendation(client, ids, app):
    login(client)
    _history(client, ids, qty_in=60, per_issue=10, n=5, span=12)       # 50 consumed in window, stock left 10
    row = [r for r in insights.analyze() if r["item"].id == ids["glove"]][0]
    assert not row["insufficient"]
    assert row["adc"] > 0 and abs(row["adc"] * row["window"] - 50) < 0.01
    assert row["rop"] >= row["adc"] * 5          # ROP = ADC x lead time (5d) + safety
    assert row["rec_qty"] >= 0 and row["rec_qty"] == max(0, row["item"].max_stock - row["position"])


def test_insights_marks_limited_data(client, ids):
    login(client)
    receive(client, ids, ids["glove"], 50)
    issue(client, ids, ids["glove"], 2)                                  # one transaction today only
    row = [r for r in insights.analyze() if r["item"].id == ids["glove"]][0]
    assert row["insufficient"] is True


def test_insights_is_rule_based_not_ai(as_user):
    html = as_user("admin").get("/inventory/insights").get_data(as_text=True)
    assert "rule-based" in html.lower() or "berbasis aturan" in html.lower()


def test_notifications_created_and_resolved(client, ids, app):
    login(client)
    notifications.force_sync()
    assert Notification.query.filter(Notification.title.ilike("%habis%")).count() >= 1   # both items have zero stock
    receive(client, ids, ids["glove"], 200)
    receive(client, ids, ids["paper"], 50, expiry=False)
    notifications.force_sync()
    open_ = Notification.query.filter(Notification.title.ilike("%habis%"), Notification.resolved_at.is_(None)).count()
    assert open_ == 0


def test_dashboard_kpi_reflects_transactions(client, ids):
    login(client)
    before = summary.inventory_value()
    receive(client, ids, ids["glove"], 10, cost=50000)
    assert summary.inventory_value() == before + 10 * 50000


def test_dashboard_renders_with_empty_stock(client):
    login(client)
    assert client.get("/inventory/").status_code == 200


def test_charts_endpoint(client, ids):
    login(client)
    receive(client, ids, ids["glove"], 10)
    r = client.get("/inventory/api/charts?range=30d")
    assert r.status_code == 200 and r.is_json


def test_excel_export_is_valid_workbook(client, ids):
    from openpyxl import load_workbook
    login(client)
    receive(client, ids, ids["glove"], 10)
    r = client.get("/inventory/reports/inventory/export?format=xlsx")
    assert r.status_code == 200 and "spreadsheetml" in r.mimetype
    wb = load_workbook(io.BytesIO(r.data))
    assert any("Sarung Tangan" in str(c.value) for row in wb.active.iter_rows() for c in row)


def test_pdf_and_csv_export(client, ids):
    login(client)
    receive(client, ids, ids["glove"], 10)
    pdf = client.get("/inventory/reports/inventory/export?format=pdf")
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF"
    csv = client.get("/inventory/reports/inventory/export?format=csv")
    assert csv.status_code == 200 and b"Sarung Tangan" in csv.data


def test_export_permission(as_user):
    assert as_user("unit").get("/inventory/reports/inventory/export?format=xlsx").status_code == 403


def test_every_report_renders(client):
    from inventory.services import reports
    login(client)
    for key in [k for k in reports.REPORT_TITLES if k != "stockcard"]:
        assert client.get(f"/inventory/reports/{key}").status_code == 200, key


# ------------------------------------------------------------------ REST API
def test_api_health_no_auth_and_no_secret_leak(client):
    r = client.get("/api/inventory/health")
    assert r.status_code == 200 and "password" not in r.get_data(as_text=True).lower()


def test_api_key_auth(app, client, monkeypatch):
    monkeypatch.setenv("MEDVORA_API_KEY", "test-key-123")
    assert client.get("/api/inventory/items").status_code == 401
    assert client.get("/api/inventory/items", headers={"X-API-Key": "wrong"}).status_code == 401
    r = client.get("/api/inventory/items", headers={"X-API-Key": "test-key-123"})
    assert r.status_code == 200 and r.json["success"] is True and len(r.json["data"]) == 2


def test_api_without_configured_key_rejects_any_key(client, monkeypatch):
    monkeypatch.delenv("MEDVORA_API_KEY", raising=False)
    app = client.application
    app.config["MEDVORA_API_KEY"] = None
    assert client.get("/api/inventory/items", headers={"X-API-Key": "anything"}).status_code == 401


def test_api_session_endpoints(client, ids):
    login(client)
    receive(client, ids, ids["glove"], 12)
    for p in ("summary", "categories", "warehouses", "stock", "alerts", "requests", f"items/{ids['glove']}"):
        r = client.get(f"/api/inventory/{p}")
        assert r.status_code == 200 and r.json["success"], p
    assert client.get("/api/inventory/items/9999").status_code == 404


def test_api_create_request_validation_and_success(client, ids, monkeypatch):
    monkeypatch.setenv("MEDVORA_API_KEY", "k")
    h = {"X-API-Key": "k"}
    assert client.post("/api/inventory/requests", json={}, headers=h).status_code == 422
    bad = client.post("/api/inventory/requests", json={"department_code": "ICU", "items": [{"item_code": "BRG-0001", "quantity": 0}]}, headers=h)
    assert bad.status_code == 422 and "items[0].quantity" in bad.json["error"]["details"]
    r = client.post("/api/inventory/requests", json={"department_code": "ICU", "priority": "Normal", "submit": True,
                                                     "items": [{"item_code": "BRG-0001", "quantity": 4}]}, headers=h)
    assert r.status_code == 201, r.json
    req = InventoryRequest.query.one()
    assert req.status == "Diajukan" and req.details[0].requested_qty == 4


def test_api_cannot_post_as_viewer_role(as_user):
    r = as_user("manajemen").post("/api/inventory/requests", json={"department_code": "ICU", "items": [{"item_code": "BRG-0001", "quantity": 1}]})
    assert r.status_code == 403


# ------------------------------------------------------------------ audit & API/system page
def test_audit_log_written_and_no_secrets(client, ids):
    from inventory.models import AuditLog
    login(client)
    receive(client, ids, ids["glove"], 10)
    assert AuditLog.query.count() > 0
    blob = " ".join(f"{a.old_value}{a.new_value}{a.ref_no}" for a in AuditLog.query.all()).lower()
    assert PW.lower() not in blob and "password_hash" not in blob


def test_api_system_page_is_standalone_and_honest(client, monkeypatch):
    monkeypatch.delenv("MEDVORA_API_KEY", raising=False)
    login(client)
    html = client.get("/inventory/integration").get_data(as_text=True)
    assert "SIMRS" not in html and "API key belum dikonfigurasi" in html
    monkeypatch.setenv("MEDVORA_API_KEY", "super-secret-key-xyz")
    html = client.get("/inventory/integration").get_data(as_text=True)
    assert "API key terkonfigurasi" in html and "super-secret-key-xyz" not in html
    assert client.post("/inventory/integration/verify").status_code in (404, 405)   # SIMRS verification removed
