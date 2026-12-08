"""Write the API's OpenAPI schema to web/openapi.json (input for the typed web client).

    python scripts/export_openapi.py        (or: cd web && npm run gen:api)
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# Importing the app must not touch the real database.
os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/openapi.db")

from smsf_auditor.api.main import app  # noqa: E402

out = ROOT / "web" / "openapi.json"
out.write_text(json.dumps(app.openapi(), indent=1) + "\n")
print(f"Wrote {out.relative_to(ROOT)}")
