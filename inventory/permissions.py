"""Role & permission matrix (enforced in the backend via @require)."""
from functools import wraps

from flask import abort, flash, jsonify, redirect, request, url_for
from flask_login import current_user

ROLE_DEFS = [
    ("admin", "Administrator", "Akses penuh sistem, manajemen pengguna, konfigurasi, dan audit log."),
    ("gudang", "Petugas Gudang", "Master barang, monitoring stok, barang masuk/keluar, distribusi, stock opname."),
    ("pengadaan", "Petugas Pengadaan", "Supplier, purchase request, purchase order, penerimaan pengadaan."),
    ("unit", "Petugas Unit", "Mengajukan permintaan, melihat status, konfirmasi penerimaan, stok unit."),
    ("kepala", "Kepala Inventory", "Persetujuan, monitoring, otorisasi penyesuaian stok, review pengadaan, laporan."),
    ("manajemen", "Manajemen Rumah Sakit", "Dashboard, MEDVORA Insights, analitik, laporan read-only."),
]

_VIEW_COMMON = {"dashboard.view", "items.view", "categories.view", "stock.view"}

ROLE_PERMS = {
    "admin": {"*"},
    "gudang": _VIEW_COMMON | {
        "items.manage", "locations.view", "expiry.view", "expiry.manage",
        "receipts.view", "receipts.manage", "issues.view", "issues.manage",
        "requests.view", "requests.process", "transfers.view", "transfers.manage", "transfers.receive",
        "returns.view", "returns.manage", "opname.view", "opname.manage",
        "suppliers.view", "po.view", "reports.view", "history.view",
    },
    "pengadaan": _VIEW_COMMON | {
        "insights.view", "suppliers.view", "suppliers.manage", "pr.view", "pr.manage",
        "po.view", "po.manage", "po.receive", "receipts.view", "receipts.manage",
        "reports.view", "history.view",
    },
    "unit": _VIEW_COMMON | {"requests.view", "requests.create", "transfers.view", "transfers.receive"},
    "kepala": _VIEW_COMMON | {
        "insights.view", "locations.view", "expiry.view", "expiry.manage", "expiry.dispose",
        "receipts.view", "issues.view", "requests.view", "requests.approve",
        "transfers.view", "returns.view", "returns.manage", "opname.view", "opname.approve",
        "suppliers.view", "pr.view", "pr.approve", "po.view", "po.approve",
        "reports.view", "history.view", "transactions.cancel",
    },
    "manajemen": _VIEW_COMMON | {
        "insights.view", "locations.view", "expiry.view", "receipts.view", "issues.view",
        "requests.view", "transfers.view", "returns.view", "opname.view", "suppliers.view",
        "pr.view", "po.view", "reports.view", "history.view",
    },
}

DEMO_ACCOUNTS = [
    ("admin", "Administrator MEDVORA", "admin"),
    ("gudang", "Rina Kusuma", "gudang"),
    ("pengadaan", "Bagas Prasetyo", "pengadaan"),
    ("unit", "Dewi Lestari", "unit"),
    ("kepala", "dr. Hendra Wijaya", "kepala"),
    ("manajemen", "dr. Maya Anggraini", "manajemen"),
]
DEMO_PASSWORD = "Medvora#2026"


def has_perm(user, perm):
    if not getattr(user, "is_authenticated", False) or user.role is None:
        return False
    perms = ROLE_PERMS.get(user.role.key, set())
    return "*" in perms or perm in perms


def wants_json():
    return request.path.startswith("/api/") or request.headers.get("X-Requested-With") == "fetch" \
        or request.accept_mimetypes.best == "application/json"


def require(*perms):
    """Decorator: user must be logged-in and own at least one of the permissions."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not current_user.is_authenticated:
                if wants_json():
                    return jsonify(success=False, error={"code": "unauthenticated", "message": "Autentikasi diperlukan"}), 401
                return redirect(url_for("inventory.login", next=request.full_path))
            if not any(has_perm(current_user, p) for p in perms):
                if wants_json():
                    return jsonify(success=False, error={"code": "forbidden", "message": "Anda tidak memiliki izin"}), 403
                abort(403)
            return fn(*a, **kw)
        return wrapper
    return deco
