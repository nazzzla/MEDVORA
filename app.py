"""Entry point.  Run:  python app.py   (or: flask --app app run)"""
import os

try:  # optional .env support
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover
    pass

import sys

from config import ConfigError
from inventory import create_app

try:  # environment comes from FLASK_ENV (default development only if unset); invalid values stop here, clearly
    app = create_app()
except (ConfigError, RuntimeError) as exc:
    sys.exit(f"MEDVORA tidak dapat dijalankan: {exc}")

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=app.config.get("DEBUG", False))
