"""Master data & identity models."""
from datetime import date

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, UniqueConstraint
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..utils import now, today


class TimestampMixin:
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    updated_at = db.Column(db.DateTime, default=now, onupdate=now, nullable=False)


class Role(db.Model):
    __tablename__ = "roles"
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(255))


class Department(TimestampMixin, db.Model):
    __tablename__ = "departments"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id"))  # default unit storage
    active = db.Column(db.Boolean, default=True, nullable=False)
    warehouse = db.relationship("Warehouse", foreign_keys=[warehouse_id])


class User(UserMixin, TimestampMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(60), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role_id = db.Column(db.Integer, db.ForeignKey("roles.id"), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"))
    active = db.Column(db.Boolean, default=True, nullable=False)
    last_login = db.Column(db.DateTime)
    role = db.relationship("Role")
    department = db.relationship("Department")

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)

    @property
    def is_active(self):  # Flask-Login
        return bool(self.active)

    @property
    def initials(self):
        parts = [p for p in self.full_name.replace("dr.", "").split() if p]
        return "".join(p[0] for p in parts[:2]).upper() or "U"


class UserPreference(db.Model):
    __tablename__ = "user_preferences"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    key = db.Column(db.String(60), nullable=False)
    value = db.Column(db.Text)
    __table_args__ = (UniqueConstraint("user_id", "key"),)


class Category(TimestampMixin, db.Model):
    __tablename__ = "categories"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(120), unique=True, nullable=False)
    icon = db.Column(db.String(40), default="package")
    description = db.Column(db.String(255))
    active = db.Column(db.Boolean, default=True, nullable=False)


class Warehouse(TimestampMixin, db.Model):
    __tablename__ = "warehouses"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    type = db.Column(db.String(40), default="Gudang")  # Gudang / Laboratorium / Unit Pelayanan
    pic_name = db.Column(db.String(120))
    description = db.Column(db.String(255))
    active = db.Column(db.Boolean, default=True, nullable=False)


class Supplier(TimestampMixin, db.Model):
    __tablename__ = "suppliers"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(160), nullable=False)
    contact_person = db.Column(db.String(120))
    phone = db.Column(db.String(40))
    email = db.Column(db.String(120))
    address = db.Column(db.String(255))
    category_note = db.Column(db.String(160))
    lead_time_days = db.Column(db.Integer, default=7, nullable=False)
    status = db.Column(db.String(20), default="Aktif", nullable=False)  # Aktif / Nonaktif
    __table_args__ = (CheckConstraint("lead_time_days >= 0"),)


class SupplierItem(db.Model):
    __tablename__ = "supplier_items"
    id = db.Column(db.Integer, primary_key=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    price = db.Column(db.Numeric(14, 2))
    __table_args__ = (UniqueConstraint("supplier_id", "item_id"),)
    supplier = db.relationship("Supplier")
    item = db.relationship("Item")


class Item(TimestampMixin, db.Model):
    __tablename__ = "items"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    name = db.Column(db.String(160), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=False)
    kind = db.Column(db.String(12), default="Medis", nullable=False)  # Medis / Nonmedis
    brand = db.Column(db.String(80))
    unit = db.Column(db.String(20), default="Pcs", nullable=False)
    description = db.Column(db.String(500))
    unit_price = db.Column(db.Numeric(14, 2), default=0, nullable=False)
    min_stock = db.Column(db.Integer, default=0, nullable=False)
    max_stock = db.Column(db.Integer, default=0, nullable=False)
    safety_stock = db.Column(db.Integer, default=0, nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"))
    has_expiry = db.Column(db.Boolean, default=True, nullable=False)
    status = db.Column(db.String(12), default="Aktif", nullable=False)  # Aktif / Nonaktif
    barcode = db.Column(db.String(60), unique=True)
    category = db.relationship("Category")
    supplier = db.relationship("Supplier")
    __table_args__ = (
        CheckConstraint("min_stock >= 0 AND max_stock >= 0 AND safety_stock >= 0"),
        CheckConstraint("unit_price >= 0"),
    )

    @property
    def is_active(self):
        return self.status == "Aktif"


class Batch(TimestampMixin, db.Model):
    __tablename__ = "inventory_batches"
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    batch_no = db.Column(db.String(60), nullable=False)
    expiry_date = db.Column(db.Date, index=True)
    received_date = db.Column(db.Date, default=today, nullable=False)
    unit_cost = db.Column(db.Numeric(14, 2), default=0, nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"))
    condition = db.Column(db.String(20), default="Baik", nullable=False)  # Baik / Rusak
    item = db.relationship("Item")
    supplier = db.relationship("Supplier")
    __table_args__ = (UniqueConstraint("item_id", "batch_no"),)

    def days_left(self, ref=None):
        if not self.expiry_date:
            return None
        return (self.expiry_date - (ref or today())).days

    def is_expired(self, ref=None):
        d = self.days_left(ref)
        return d is not None and d <= 0

    def expiry_class(self, ref=None):
        d = self.days_left(ref)
        if d is None:
            return "Tanpa Expiry"
        if d <= 0:
            return "Kedaluwarsa"
        if d <= 30:
            return "Peringatan"
        if d <= 90:
            return "Perhatian"
        return "Aman"


class StockBalance(db.Model):
    """Physical stock of one batch in one location.

    quantity    = physical units on shelf (includes quarantined & reserved)
    quarantined = part of quantity that cannot be used (damaged/quarantine)
    reserved    = part of quantity allocated to a prepared transfer
    available   = quantity - quarantined - reserved (0 when the batch is expired)
    """
    __tablename__ = "stock_balances"
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    batch_id = db.Column(db.Integer, db.ForeignKey("inventory_batches.id"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id"), nullable=False, index=True)
    quantity = db.Column(db.Integer, default=0, nullable=False)
    quarantined = db.Column(db.Integer, default=0, nullable=False)
    reserved = db.Column(db.Integer, default=0, nullable=False)
    updated_at = db.Column(db.DateTime, default=now, onupdate=now)
    item = db.relationship("Item")
    batch = db.relationship("Batch")
    warehouse = db.relationship("Warehouse")
    __table_args__ = (
        UniqueConstraint("batch_id", "warehouse_id"),
        CheckConstraint("quantity >= 0", name="ck_balance_qty_nonneg"),
        CheckConstraint("quarantined >= 0 AND reserved >= 0", name="ck_balance_parts_nonneg"),
        CheckConstraint("quarantined + reserved <= quantity", name="ck_balance_parts_le_qty"),
    )

    @property
    def usable(self):
        """Quantity usable for clinical use (not expired, not damaged, not quarantined)."""
        if self.batch.condition != "Baik" or self.batch.is_expired():
            return 0
        return max(0, self.quantity - self.quarantined)

    @property
    def available(self):
        if self.batch.condition != "Baik" or self.batch.is_expired():
            return 0
        return max(0, self.quantity - self.quarantined - self.reserved)
