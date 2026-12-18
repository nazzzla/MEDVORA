"""Automatic document numbers, e.g. GR-20261215-0001."""
from sqlalchemy import func

from ..extensions import db
from ..utils import today


def next_number(prefix, model, when=None):
    from .audit import _override  # seeding backdates documents; numbers follow the document date
    d = (when or (_override["t"].date() if _override["t"] else today()))
    stem = f"{prefix}-{d:%Y%m%d}-"
    last = db.session.query(func.max(model.number)).filter(model.number.like(stem + "%")).scalar()
    seq = int(last.split("-")[-1]) + 1 if last else 1
    return f"{stem}{seq:04d}"


def next_code(prefix, model, column, width=4):
    """Sequential master codes, e.g. BRG-0001."""
    last = db.session.query(func.max(column)).filter(column.like(prefix + "-%")).scalar()
    seq = int(last.split("-")[-1]) + 1 if last else 1
    return f"{prefix}-{seq:0{width}d}"
