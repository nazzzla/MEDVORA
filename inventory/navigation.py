"""Sidebar structure (label, endpoint, kwargs, icon, permission)."""

NAV = [
    ("OVERVIEW", [
        ("Dashboard", "inventory.dashboard", {}, "layout-dashboard", "dashboard.view"),
        ("MEDVORA Insights", "inventory.insights_page", {}, "sparkles", "insights.view"),
    ]),
    ("INVENTORY", [
        ("Master Barang", "inventory.items", {}, "package", "items.view"),
        ("Kategori Barang", "inventory.categories", {}, "tags", "categories.view"),
        ("Lokasi Penyimpanan", "inventory.locations", {}, "warehouse", "locations.view"),
        ("Monitoring Stok", "inventory.stock_monitor", {}, "activity", "stock.view"),
        ("Batch dan Kedaluwarsa", "inventory.expiry", {}, "calendar-clock", "expiry.view"),
    ]),
    ("TRANSAKSI", [
        ("Barang Masuk", "inventory.receipts", {}, "package-plus", "receipts.view"),
        ("Barang Keluar", "inventory.issues", {}, "package-minus", "issues.view"),
        ("Permintaan Barang", "inventory.requests", {}, "clipboard-list", "requests.view"),
        ("Distribusi Antarunit", "inventory.transfers", {}, "truck", "transfers.view"),
        ("Retur Barang", "inventory.stock_returns", {}, "undo-2", "returns.view"),
        ("Stock Opname", "inventory.opname", {}, "clipboard-check", "opname.view"),
    ]),
    ("PENGADAAN", [
        ("Data Supplier", "inventory.suppliers", {}, "building-2", "suppliers.view"),
        ("Purchase Request", "inventory.purchase_requests", {}, "file-pen-line", "pr.view"),
        ("Purchase Order", "inventory.purchase_orders", {}, "shopping-cart", "po.view"),
        ("Penerimaan Pengadaan", "inventory.po_receiving", {}, "package-check", "po.receive"),
    ]),
    ("LAPORAN & ANALYTICS", [
        ("Laporan Persediaan", "inventory.report_view", {"key": "inventory"}, "file-bar-chart", "reports.view"),
        ("Riwayat Transaksi", "inventory.report_view", {"key": "history"}, "history", "history.view"),
        ("Laporan Pengadaan", "inventory.report_view", {"key": "procurement"}, "receipt-text", "reports.view"),
        ("Laporan Kedaluwarsa", "inventory.report_view", {"key": "expiry"}, "calendar-x", "reports.view"),
        ("Kartu Stok", "inventory.report_view", {"key": "stockcard"}, "book-open", "reports.view"),
        ("Analisis Penggunaan", "inventory.report_view", {"key": "usage"}, "chart-column", "reports.view"),
    ]),
    ("SYSTEM", [
        ("Manajemen Pengguna", "inventory.users", {}, "users", "users.manage"),
        ("Audit Log", "inventory.audit_log", {}, "shield-check", "audit.view"),
        ("API & Sistem", "inventory.integration", {}, "plug-zap", "integration.view"),
        ("Pengaturan", "inventory.settings", {}, "settings", "settings.manage"),
    ]),
]
