"""Audit trail + approval history helpers. Never log secrets."""
import json
from decimal import Decimal

from flask import has_request_context, request
from flask_login import current_user

from ..extensions import db
from ..models import ApprovalHistory, AuditLog
from ..utils import now

_override = {"t": None}  # seeding: backdate audit rows
_SENSITIVE = {"password", "password_hash", "secret", "token", "secret_key"}


def _clean(value):
    if value is None:
        return None
    if isinstance(value, dict):
        value = {k: ("***" if k.lower() in _SENSITIVE else v) for k, v in value.items()}

    def default(o):
        if isinstance(o, Decimal):
            return float(o)
        return str(o)
    return json.dumps(value, default=default, ensure_ascii=False)[:2000]


def log(action, module, record_id=None, ref_no=None, old=None, new=None, user=None):
    u = user or (current_user if has_request_context() and current_user.is_authenticated else None)
    ip = request.remote_addr if has_request_context() else None
    entry = AuditLog(
        user_id=getattr(u, "id", None), username=getattr(u, "username", "system"),
        role=u.role.name if u is not None and getattr(u, "role", None) else None,
        action=action, module=module, record_id=str(record_id) if record_id is not None else None,
        created_at=_override["t"] or now(),
        ref_no=ref_no, old_value=_clean(old), new_value=_clean(new), ip_address=ip)
    db.session.add(entry)
    return entry


def approval(entity_type, entity_id, action, from_status=None, to_status=None, note=None, user=None):
    u = user or (current_user if has_request_context() and current_user.is_authenticated else None)
    row = ApprovalHistory(entity_type=entity_type, entity_id=entity_id, action=action,
                          from_status=from_status, to_status=to_status, note=note,
                          user_id=getattr(u, "id", None), created_at=_override["t"] or now())
    db.session.add(row)
    return row
