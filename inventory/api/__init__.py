"""MEDVORA REST API  (/api/inventory).

Authentication: either an authenticated MEDVORA session (browser, permissions apply) or the header
`X-API-Key: <MEDVORA_API_KEY>` for scripts and other external clients. The key is read from the
environment variable MEDVORA_API_KEY and grants read access plus creating inventory requests.
Responses: {"success": true, "data": ..., "meta": {...}}  or  {"success": false, "error": {"code","message","details"}}.
"""
import os
from functools import wraps

from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user
from flask_wtf.csrf import CSRFError, validate_csrf
from wtforms.validators import ValidationError

from ..extensions import csrf
from ..permissions import has_perm

api_bp = Blueprint("inventory_api", __name__, url_prefix="/api/inventory")
csrf.exempt(api_bp)


def ok(data=None, status=200, **meta):
    return jsonify(success=True, data=data, meta=meta or None), status


def err(code, message, status=400, details=None):
    return jsonify(success=False, error=dict(code=code, message=message, details=details)), status


def _key_ok():
    key = os.environ.get("MEDVORA_API_KEY") or current_app.config.get("MEDVORA_API_KEY")
    sent = request.headers.get("X-API-Key")
    return bool(key and sent and sent == key)


def api_auth(perm):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if _key_ok():
                request.api_key_auth = True
                return fn(*a, **kw)
            if not current_user.is_authenticated:
                return err("unauthenticated", "Autentikasi diperlukan (sesi MEDVORA atau header X-API-Key).", 401)
            if not has_perm(current_user, perm):
                return err("forbidden", "Peran Anda tidak memiliki izin untuk endpoint ini.", 403)
            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                try:
                    validate_csrf(request.headers.get("X-CSRFToken", ""))
                except (CSRFError, ValidationError):
                    return err("csrf_failed", "Token CSRF tidak valid atau tidak ada (header X-CSRFToken).", 400)
            request.api_key_auth = False
            return fn(*a, **kw)
        return wrapper
    return deco


from . import views  # noqa: E402,F401
