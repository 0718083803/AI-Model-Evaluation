from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    monkeypatch.setenv("NEXORA_DATA_DIR", str(d))
    from nexora_eval import config, db

    config.reset_settings_cache()
    db.reset_engine()
    yield d
    from nexora_eval import jobs

    jobs.runner.stop()
    db.reset_engine()
    config.reset_settings_cache()


@pytest.fixture()
def client(data_dir):
    from fastapi.testclient import TestClient

    from nexora_eval.main import create_app

    with TestClient(create_app(), headers={"X-Nexora-Client": "1"}) as c:
        yield c


@pytest.fixture()
def db_ready(data_dir):
    """Database migrated, handlers registered, no web server."""
    from nexora_eval.db import migrate, session_scope
    from nexora_eval.evaluation.templates import seed_defaults
    from nexora_eval.main import startup  # noqa: F401  (imports handler modules)
    import nexora_eval.dataset.service  # noqa: F401
    import nexora_eval.documents.service  # noqa: F401
    import nexora_eval.evaluation.runner  # noqa: F401
    import nexora_eval.modellab.service  # noqa: F401

    migrate()
    with session_scope() as s:
        seed_defaults(s)
    return data_dir


REAL_DOCS = Path(os.environ.get("NEXORA_REAL_DOCS", "/mnt/user-data/uploads/OFFLINE AI BENCHMARK PLATFORM"))
