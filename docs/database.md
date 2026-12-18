# Skema Database

33 tabel: `roles, departments, users, user_preferences, categories, warehouses, suppliers, supplier_items, items, inventory_batches, stock_balances, stock_movements, stock_receipts(+_details), stock_issues(+_details), inventory_requests(+_details), stock_transfers(+_details), stock_reservations, purchase_requests(+_details), purchase_orders(+_details), stock_opnames(+_details), stock_returns(+_details), approval_history, notifications, notification_reads, audit_logs`.

```mermaid
erDiagram
  CATEGORIES ||--o{ ITEMS : has
  SUPPLIERS ||--o{ ITEMS : default_supplier
  ITEMS ||--o{ INVENTORY_BATCHES : has
  INVENTORY_BATCHES ||--o{ STOCK_BALANCES : in
  WAREHOUSES ||--o{ STOCK_BALANCES : holds
  ITEMS ||--o{ STOCK_MOVEMENTS : ledger
  DEPARTMENTS ||--o{ INVENTORY_REQUESTS : makes
  INVENTORY_REQUESTS ||--|{ INVENTORY_REQUEST_DETAILS : lines
  INVENTORY_REQUESTS ||--o| STOCK_TRANSFERS : fulfilled_by
  STOCK_TRANSFERS ||--|{ STOCK_TRANSFER_DETAILS : lines
  SUPPLIERS ||--o{ PURCHASE_ORDERS : receives
  PURCHASE_REQUESTS ||--o| PURCHASE_ORDERS : converted_to
  PURCHASE_ORDERS ||--|{ PURCHASE_ORDER_DETAILS : lines
  PURCHASE_ORDERS ||--o{ STOCK_RECEIPTS : received_by
  STOCK_RECEIPTS ||--|{ STOCK_RECEIPT_DETAILS : lines
  STOCK_ISSUES ||--|{ STOCK_ISSUE_DETAILS : lines
  STOCK_OPNAMES ||--|{ STOCK_OPNAME_DETAILS : lines
  STOCK_RETURNS ||--|{ STOCK_RETURN_DETAILS : lines
  ROLES ||--o{ USERS : has
  USERS ||--o{ AUDIT_LOGS : writes
```

Constraint penting: `quantity >= 0`, `quarantined >= 0`, `reserved >= 0`, `quarantined + reserved <= quantity`; unik `(item, batch, warehouse)`; kode/nomor dokumen unik.
Seed demo: 117 barang, ±10.6 ribu baris ledger, 236 penerimaan, 1699 pengeluaran, 194 PO, 15 permintaan (data fiktif konsisten dengan ledger).
