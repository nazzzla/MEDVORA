"""Transactional models: ledger, receipts, issues, requests, transfers, procurement, opname, returns."""
from sqlalchemy import CheckConstraint, UniqueConstraint

from ..extensions import db
from ..utils import now, today
from .core import TimestampMixin


class StockMovement(db.Model):
    """Immutable stock ledger. Every confirmed change of physical stock writes rows here."""
    __tablename__ = "stock_movements"
    id = db.Column(db.Integer, primary_key=True)
    movement_date = db.Column(db.DateTime, default=now, nullable=False, index=True)
    type = db.Column(db.String(20), nullable=False, index=True)
    # RECEIPT ISSUE TRANSFER_OUT TRANSFER_IN OPNAME_ADJ RETURN_IN RETURN_OUT DISPOSAL REVERSAL
    ref_type = db.Column(db.String(30))
    ref_id = db.Column(db.Integer)
    ref_no = db.Column(db.String(40), index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    batch_id = db.Column(db.Integer, db.ForeignKey("inventory_batches.id"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id"), nullable=False, index=True)
    qty_in = db.Column(db.Integer, default=0, nullable=False)
    qty_out = db.Column(db.Integer, default=0, nullable=False)
    balance_after = db.Column(db.Integer, default=0, nullable=False)  # item total in this warehouse
    unit_cost = db.Column(db.Numeric(14, 2), default=0, nullable=False)
    is_consumption = db.Column(db.Boolean, default=False, nullable=False, index=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"))
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    notes = db.Column(db.String(255))
    item = db.relationship("Item")
    batch = db.relationship("Batch")
    warehouse = db.relationship("Warehouse")
    department = db.relationship("Department")
    user = db.relationship("User")
    __table_args__ = (CheckConstraint("qty_in >= 0 AND qty_out >= 0"),)


class StockReceipt(TimestampMixin, db.Model):
    __tablename__ = "stock_receipts"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(40), unique=True, nullable=False)
    receipt_date = db.Column(db.Date, default=today, nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"))
    po_id = db.Column(db.Integer, db.ForeignKey("purchase_orders.id"))
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id"), nullable=False)
    status = db.Column(db.String(20), default="Draft", nullable=False)  # Draft / Confirmed / Dibatalkan
    received_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    notes = db.Column(db.String(255))
    delivery_note = db.Column(db.String(60))
    total_value = db.Column(db.Numeric(16, 2), default=0)
    confirmed_at = db.Column(db.DateTime)
    supplier = db.relationship("Supplier")
    po = db.relationship("PurchaseOrder", backref="receipts")
    warehouse = db.relationship("Warehouse")
    received_by = db.relationship("User", foreign_keys=[received_by_id])
    details = db.relationship("StockReceiptDetail", backref="receipt", cascade="all, delete-orphan")


class StockReceiptDetail(db.Model):
    __tablename__ = "stock_receipt_details"
    id = db.Column(db.Integer, primary_key=True)
    receipt_id = db.Column(db.Integer, db.ForeignKey("stock_receipts.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    batch_id = db.Column(db.Integer, db.ForeignKey("inventory_batches.id"))
    batch_no = db.Column(db.String(60), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_cost = db.Column(db.Numeric(14, 2), default=0, nullable=False)
    expiry_date = db.Column(db.Date)
    condition = db.Column(db.String(20), default="Baik", nullable=False)
    notes = db.Column(db.String(255))
    item = db.relationship("Item")
    batch = db.relationship("Batch")
    __table_args__ = (CheckConstraint("quantity > 0"),)


class StockIssue(TimestampMixin, db.Model):
    __tablename__ = "stock_issues"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(40), unique=True, nullable=False)
    issue_date = db.Column(db.Date, default=today, nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id"), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"))
    purpose = db.Column(db.String(40), default="Pemakaian Unit", nullable=False)
    is_consumption = db.Column(db.Boolean, default=True, nullable=False)
    status = db.Column(db.String(20), default="Draft", nullable=False)
    issued_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    notes = db.Column(db.String(255))
    confirmed_at = db.Column(db.DateTime)
    warehouse = db.relationship("Warehouse")
    department = db.relationship("Department")
    issued_by = db.relationship("User")
    details = db.relationship("StockIssueDetail", backref="issue", cascade="all, delete-orphan",
                              order_by="StockIssueDetail.id")


class StockIssueDetail(db.Model):
    __tablename__ = "stock_issue_details"
    id = db.Column(db.Integer, primary_key=True)
    issue_id = db.Column(db.Integer, db.ForeignKey("stock_issues.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    batch_id = db.Column(db.Integer, db.ForeignKey("inventory_batches.id"))  # assigned at confirmation (FEFO/FIFO)
    quantity = db.Column(db.Integer, nullable=False)
    unit_cost = db.Column(db.Numeric(14, 2), default=0, nullable=False)
    item = db.relationship("Item")
    batch = db.relationship("Batch")
    __table_args__ = (CheckConstraint("quantity > 0"),)


class InventoryRequest(TimestampMixin, db.Model):
    __tablename__ = "inventory_requests"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(40), unique=True, nullable=False)
    request_date = db.Column(db.Date, default=today, nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=False)
    requester_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    priority = db.Column(db.String(12), default="Normal", nullable=False)  # Rendah Normal Tinggi Urgen
    status = db.Column(db.String(20), default="Draft", nullable=False, index=True)
    needed_date = db.Column(db.Date)
    notes = db.Column(db.String(255))
    rejection_reason = db.Column(db.String(255))
    approved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    approved_at = db.Column(db.DateTime)
    department = db.relationship("Department")
    requester = db.relationship("User", foreign_keys=[requester_id])
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])
    details = db.relationship("InventoryRequestDetail", backref="request", cascade="all, delete-orphan",
                              order_by="InventoryRequestDetail.id")


class InventoryRequestDetail(db.Model):
    __tablename__ = "inventory_request_details"
    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("inventory_requests.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    requested_qty = db.Column(db.Integer, nullable=False)
    approved_qty = db.Column(db.Integer, default=0, nullable=False)
    fulfilled_qty = db.Column(db.Integer, default=0, nullable=False)
    item = db.relationship("Item")
    __table_args__ = (CheckConstraint("requested_qty > 0"),)


class StockTransfer(TimestampMixin, db.Model):
    __tablename__ = "stock_transfers"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(40), unique=True, nullable=False)
    source_id = db.Column(db.Integer, db.ForeignKey("warehouses.id"), nullable=False)
    dest_id = db.Column(db.Integer, db.ForeignKey("warehouses.id"), nullable=False)
    request_id = db.Column(db.Integer, db.ForeignKey("inventory_requests.id"))
    status = db.Column(db.String(20), default="Draft", nullable=False, index=True)
    # Draft / Siap Dikirim / Dalam Perjalanan / Diterima / Dibatalkan
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    receiver_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    transfer_date = db.Column(db.Date, default=today, nullable=False)
    dispatched_at = db.Column(db.DateTime)
    received_at = db.Column(db.DateTime)
    ready_at = db.Column(db.DateTime)
    notes = db.Column(db.String(255))
    source = db.relationship("Warehouse", foreign_keys=[source_id])
    dest = db.relationship("Warehouse", foreign_keys=[dest_id])
    request = db.relationship("InventoryRequest", backref="transfers")
    sender = db.relationship("User", foreign_keys=[sender_id])
    receiver = db.relationship("User", foreign_keys=[receiver_id])
    details = db.relationship("StockTransferDetail", backref="transfer", cascade="all, delete-orphan",
                              order_by="StockTransferDetail.id")


class StockTransferDetail(db.Model):
    __tablename__ = "stock_transfer_details"
    id = db.Column(db.Integer, primary_key=True)
    transfer_id = db.Column(db.Integer, db.ForeignKey("stock_transfers.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    batch_id = db.Column(db.Integer, db.ForeignKey("inventory_batches.id"))
    quantity = db.Column(db.Integer, nullable=False)
    item = db.relationship("Item")
    batch = db.relationship("Batch")
    __table_args__ = (CheckConstraint("quantity > 0"),)


class StockReservation(db.Model):
    """Stock held for a prepared transfer (so that approval alone never deducts stock)."""
    __tablename__ = "stock_reservations"
    id = db.Column(db.Integer, primary_key=True)
    transfer_id = db.Column(db.Integer, db.ForeignKey("stock_transfers.id"), nullable=False)
    detail_id = db.Column(db.Integer, db.ForeignKey("stock_transfer_details.id"))
    batch_id = db.Column(db.Integer, db.ForeignKey("inventory_batches.id"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(12), default="Aktif", nullable=False)  # Aktif / Dipakai / Dilepas
    created_at = db.Column(db.DateTime, default=now)


class PurchaseRequest(TimestampMixin, db.Model):
    __tablename__ = "purchase_requests"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(40), unique=True, nullable=False)
    request_date = db.Column(db.Date, default=today, nullable=False)
    requester_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    reason = db.Column(db.String(255))
    priority = db.Column(db.String(12), default="Normal", nullable=False)
    status = db.Column(db.String(20), default="Draft", nullable=False)
    # Draft / Pending Approval / Approved / Rejected / Converted
    rejection_reason = db.Column(db.String(255))
    approved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    requester = db.relationship("User", foreign_keys=[requester_id])
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])
    details = db.relationship("PurchaseRequestDetail", backref="pr", cascade="all, delete-orphan",
                              order_by="PurchaseRequestDetail.id")

    @property
    def estimated_total(self):
        return sum((d.quantity * d.est_unit_cost for d in self.details), 0)


class PurchaseRequestDetail(db.Model):
    __tablename__ = "purchase_request_details"
    id = db.Column(db.Integer, primary_key=True)
    pr_id = db.Column(db.Integer, db.ForeignKey("purchase_requests.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    est_unit_cost = db.Column(db.Numeric(14, 2), default=0, nullable=False)
    item = db.relationship("Item")
    __table_args__ = (CheckConstraint("quantity > 0"),)


class PurchaseOrder(TimestampMixin, db.Model):
    __tablename__ = "purchase_orders"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(40), unique=True, nullable=False)
    order_date = db.Column(db.Date, default=today, nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=False)
    pr_id = db.Column(db.Integer, db.ForeignKey("purchase_requests.id"))
    eta_date = db.Column(db.Date)
    status = db.Column(db.String(20), default="Draft", nullable=False, index=True)
    # Draft / Pending Approval / Approved / Ordered / Partially Received / Received / Cancelled
    notes = db.Column(db.String(255))
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    approved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    approved_at = db.Column(db.DateTime)
    ordered_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    supplier = db.relationship("Supplier")
    pr = db.relationship("PurchaseRequest")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])
    details = db.relationship("PurchaseOrderDetail", backref="po", cascade="all, delete-orphan",
                              order_by="PurchaseOrderDetail.id")

    @property
    def total(self):
        return sum((d.quantity * d.unit_price for d in self.details), 0)

    @property
    def is_late(self):
        return self.status in ("Ordered", "Partially Received") and self.eta_date and self.eta_date < today()

    @property
    def outstanding_qty(self):
        return sum(d.remaining for d in self.details)


class PurchaseOrderDetail(db.Model):
    __tablename__ = "purchase_order_details"
    id = db.Column(db.Integer, primary_key=True)
    po_id = db.Column(db.Integer, db.ForeignKey("purchase_orders.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Numeric(14, 2), default=0, nullable=False)
    received_qty = db.Column(db.Integer, default=0, nullable=False)
    item = db.relationship("Item")
    __table_args__ = (CheckConstraint("quantity > 0"), CheckConstraint("received_qty >= 0"))

    @property
    def remaining(self):
        return max(0, self.quantity - self.received_qty)


class StockOpname(TimestampMixin, db.Model):
    __tablename__ = "stock_opnames"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(40), unique=True, nullable=False)
    opname_date = db.Column(db.Date, default=today, nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id"), nullable=False)
    status = db.Column(db.String(24), default="Draft", nullable=False)
    # Draft / Menunggu Persetujuan / Disetujui / Ditolak / Selesai
    counted_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    approved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    adjusted_at = db.Column(db.DateTime)
    counted_at = db.Column(db.DateTime, default=now)
    notes = db.Column(db.String(255))
    warehouse = db.relationship("Warehouse")
    counted_by = db.relationship("User", foreign_keys=[counted_by_id])
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])
    details = db.relationship("StockOpnameDetail", backref="opname", cascade="all, delete-orphan",
                              order_by="StockOpnameDetail.id")


class StockOpnameDetail(db.Model):
    __tablename__ = "stock_opname_details"
    id = db.Column(db.Integer, primary_key=True)
    opname_id = db.Column(db.Integer, db.ForeignKey("stock_opnames.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    batch_id = db.Column(db.Integer, db.ForeignKey("inventory_batches.id"), nullable=False)
    system_qty = db.Column(db.Integer, nullable=False)   # snapshot at counting time
    physical_qty = db.Column(db.Integer, nullable=False)
    difference = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(255))
    item = db.relationship("Item")
    batch = db.relationship("Batch")


class StockReturn(TimestampMixin, db.Model):
    __tablename__ = "stock_returns"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(40), unique=True, nullable=False)
    return_date = db.Column(db.Date, default=today, nullable=False)
    type = db.Column(db.String(24), nullable=False)  # Retur ke Supplier / Retur dari Unit
    reason_type = db.Column(db.String(24), nullable=False)  # Rusak / Tidak Sesuai / Kedaluwarsa / Lainnya
    ref_no = db.Column(db.String(40))
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"))
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"))
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id"), nullable=False)
    status = db.Column(db.String(20), default="Draft", nullable=False)  # Draft / Selesai / Dibatalkan
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    notes = db.Column(db.String(255))
    supplier = db.relationship("Supplier")
    department = db.relationship("Department")
    warehouse = db.relationship("Warehouse")
    user = db.relationship("User")
    details = db.relationship("StockReturnDetail", backref="ret", cascade="all, delete-orphan",
                              order_by="StockReturnDetail.id")


class StockReturnDetail(db.Model):
    __tablename__ = "stock_return_details"
    id = db.Column(db.Integer, primary_key=True)
    return_id = db.Column(db.Integer, db.ForeignKey("stock_returns.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    batch_id = db.Column(db.Integer, db.ForeignKey("inventory_batches.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    condition = db.Column(db.String(20), default="Baik", nullable=False)  # Baik / Rusak / Kedaluwarsa
    reason = db.Column(db.String(255))
    item = db.relationship("Item")
    batch = db.relationship("Batch")
    __table_args__ = (CheckConstraint("quantity > 0"),)


class ApprovalHistory(db.Model):
    __tablename__ = "approval_history"
    id = db.Column(db.Integer, primary_key=True)
    entity_type = db.Column(db.String(30), nullable=False, index=True)
    entity_id = db.Column(db.Integer, nullable=False, index=True)
    action = db.Column(db.String(40), nullable=False)
    from_status = db.Column(db.String(30))
    to_status = db.Column(db.String(30))
    note = db.Column(db.String(255))
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    user = db.relationship("User")


class Notification(db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(80), nullable=False, index=True)
    type = db.Column(db.String(40), nullable=False)
    priority = db.Column(db.String(10), default="Sedang", nullable=False)  # Tinggi / Sedang / Rendah
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.String(300))
    link = db.Column(db.String(200))
    roles = db.Column(db.String(120), default="*")  # csv of role keys, '*' = all
    resolved = db.Column(db.Boolean, default=False, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    resolved_at = db.Column(db.DateTime)


class NotificationRead(db.Model):
    __tablename__ = "notification_reads"
    id = db.Column(db.Integer, primary_key=True)
    notification_id = db.Column(db.Integer, db.ForeignKey("notifications.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    __table_args__ = (UniqueConstraint("notification_id", "user_id"),)


class AuditLog(db.Model):
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=now, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    username = db.Column(db.String(60))
    role = db.Column(db.String(60))
    action = db.Column(db.String(40), nullable=False, index=True)
    module = db.Column(db.String(40), nullable=False)
    record_id = db.Column(db.String(40))
    ref_no = db.Column(db.String(40))
    old_value = db.Column(db.Text)
    new_value = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
