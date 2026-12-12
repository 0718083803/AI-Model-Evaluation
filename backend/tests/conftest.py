from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    monkeypatch.setenv("EVAL_DATA_DIR", str(d))
    from eval_lab import config, db

    config.reset_settings_cache()
    db.reset_engine()
    yield d
    from eval_lab import jobs

    jobs.runner.stop()
    db.reset_engine()
    config.reset_settings_cache()


@pytest.fixture()
def client(data_dir):
    from fastapi.testclient import TestClient

    from eval_lab.main import create_app

    with TestClient(create_app(), headers={"X-Eval-Client": "1"}) as c:
        yield c


@pytest.fixture()
def db_ready(data_dir):
    """Database migrated, handlers registered, no web server."""
    from eval_lab.db import migrate, session_scope
    from eval_lab.evaluation.templates import seed_defaults
    from eval_lab.main import startup  # noqa: F401  (imports handler modules)
    import eval_lab.dataset.service  # noqa: F401
    import eval_lab.documents.service  # noqa: F401
    import eval_lab.evaluation.runner  # noqa: F401
    import eval_lab.modellab.service  # noqa: F401

    migrate()
    with session_scope() as s:
        seed_defaults(s)
    return data_dir


REAL_DOCS = Path(os.environ.get("EVAL_REAL_DOCS", "/mnt/user-data/uploads/OFFLINE AI BENCHMARK PLATFORM"))
