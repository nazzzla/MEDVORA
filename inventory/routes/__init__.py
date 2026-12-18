from flask import Blueprint

bp = Blueprint("inventory", __name__, url_prefix="/inventory", template_folder="../templates",
               static_folder="../static", static_url_path="/static")

from . import helpers  # noqa: E402,F401  (context processors, filters)
from . import (auth, dashboard, masters, stockviews, receipts_issues, requests_transfers,  # noqa: E402,F401
               procurement, opname_returns, reports, system)
