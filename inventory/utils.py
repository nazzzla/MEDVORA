"""Small shared helpers (dates, numbers, formatting, pagination)."""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

MONTHS_ID = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
DAYS_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
MONTHS_FULL_ID = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
                  "September", "Oktober", "November", "Desember"]


def now():
    return datetime.now().replace(microsecond=0)


def today():
    return date.today()


def to_int(value, default=0):
    try:
        return int(str(value).strip().replace(".", "").replace(",", "")) if value not in (None, "") else default
    except (ValueError, TypeError):
        return default


def to_decimal(value, default=Decimal("0")):
    if value in (None, ""):
        return default
    try:
        return Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return default


def to_date(value, default=None):
    if not value:
        return default
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except ValueError:
        return default


def rupiah(value, short=False):
    try:
        v = Decimal(str(value or 0))
    except InvalidOperation:
        v = Decimal(0)
    if short:
        a = abs(v)
        if a >= 1_000_000_000:
            return "Rp %s M" % f"{v / 1_000_000_000:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        if a >= 1_000_000:
            return "Rp %s jt" % f"{v / 1_000_000:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "Rp " + f"{int(round(v)):,}".replace(",", ".")


def num(value):
    try:
        return f"{int(value):,}".replace(",", ".")
    except (TypeError, ValueError):
        return str(value)


def fmt_date(value, with_time=False):
    if not value:
        return "-"
    if isinstance(value, datetime):
        s = f"{value.day:02d} {MONTHS_ID[value.month - 1]} {value.year}"
        return s + (f" {value:%H:%M}" if with_time else "")
    return f"{value.day:02d} {MONTHS_ID[value.month - 1]} {value.year}"


def day_name(value):
    return DAYS_ID[value.weekday()]


def date_range_from_key(key, start=None, end=None):
    """Return (start_date, end_date) for the dashboard / report filters."""
    end_d = today()
    if key == "custom":
        s, e = to_date(start), to_date(end)
        if s and e and s <= e:
            return s, e
        key = "30d"
    days = {"7d": 6, "30d": 29, "3m": 89, "1y": 364}.get(key, 29)
    return end_d - timedelta(days=days), end_d


class Page:
    """Minimal pagination wrapper around a SQLAlchemy query or list."""

    def __init__(self, items, page, per_page, total):
        self.items, self.page, self.per_page, self.total = items, page, per_page, total
        self.pages = max(1, (total + per_page - 1) // per_page)
        self.has_prev, self.has_next = page > 1, page < self.pages

    @property
    def start(self):
        return (self.page - 1) * self.per_page + 1 if self.total else 0

    @property
    def end(self):
        return min(self.total, self.page * self.per_page)

    def iter_pages(self):
        """Page numbers with None as ellipsis."""
        out, last = [], 0
        for p in range(1, self.pages + 1):
            if p in (1, self.pages) or abs(p - self.page) <= 1:
                if last and p - last > 1:
                    out.append(None)
                out.append(p)
                last = p
        return out

    def window(self):
        lo, hi = max(1, self.page - 2), min(self.pages, self.page + 2)
        return range(lo, hi + 1)


def paginate(query, page, per_page=15):
    page = max(1, to_int(page, 1))
    if isinstance(query, list):
        total = len(query)
        return Page(query[(page - 1) * per_page: page * per_page], page, per_page, total)
    total = query.order_by(None).count()
    items = query.limit(per_page).offset((page - 1) * per_page).all()
    return Page(items, page, per_page, total)
