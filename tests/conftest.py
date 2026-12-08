import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="smsf-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["STORAGE_DIR"] = f"{_tmp}/uploads"
os.environ["LLM_PROVIDER"] = "offline"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from smsf_auditor.api.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def demo(client):
    r = client.post("/demo/seed")
    assert r.status_code == 200, r.text
    return r.json()
