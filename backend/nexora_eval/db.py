"""Database engine, sessions and the controlled migration runner."""
from __future__ import annotations

import logging
import shutil
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import data_dir

log = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def new_id(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:20]}"


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


_engine: Engine | None = None
_Session: sessionmaker | None = None


def db_path() -> Path:
    return data_dir() / "nexora_eval.sqlite3"


def get_engine() -> Engine:
    global _engine, _Session
    if _engine is None:
        _engine = create_engine(
            f"sqlite:///{db_path()}",
            connect_args={"check_same_thread": False, "timeout": 30},
            future=True,
        )

        @event.listens_for(_engine, "connect")
        def _pragmas(dbapi_conn, _):  # noqa: ANN001
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

        _Session = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    return _engine


def reset_engine() -> None:
    """Used by tests to point at a fresh data directory."""
    global _engine, _Session
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _Session = None


@contextmanager
def session_scope() -> Iterator[Session]:
    get_engine()
    assert _Session is not None
    s: Session = _Session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def get_session() -> Iterator[Session]:
    """FastAPI dependency."""
    with session_scope() as s:
        yield s


# --------------------------------------------------------------------------------------
# Migrations
# --------------------------------------------------------------------------------------
# Each migration is (version, description, fn(connection)). Migrations are applied in
# order inside a transaction, after a file-level backup of the database is taken.
# Never edit a released migration; append a new one.

Migration = tuple[int, str, Callable]


def _m1_initial(conn) -> None:  # noqa: ANN001
    from . import orm  # noqa: F401  (registers tables)

    Base.metadata.create_all(conn)


def _m2_free_model_generation(conn) -> None:  # noqa: ANN001
    """Free local model integration: question generation metadata, batches, verification, suite categories."""
    from . import orm

    def cols(table: str) -> set[str]:
        return {r[1] for r in conn.execute(text(f"PRAGMA table_info({table})"))}

    add = {
        "questions": [("record_label", "VARCHAR(40)"), ("subtopic", "VARCHAR(200)"), ("form", "VARCHAR(40)"),
                      ("generation_model_id", "VARCHAR(40)"), ("prompt_version", "VARCHAR(40)"),
                      ("generation_config", "JSON"), ("generation_batch_id", "VARCHAR(40)"),
                      ("verification_status", "VARCHAR(40)"), ("exam_board", "VARCHAR(100)"),
                      ("exam_session", "VARCHAR(60)"), ("paper_number", "VARCHAR(20)"),
                      ("subquestion_number", "VARCHAR(40)"), ("visual_refs", "JSON"), ("content_hash", "VARCHAR(40)")],
        "benchmark_suites": [("category", "VARCHAR(30)")],
    }
    for table, columns in add.items():
        have = cols(table)
        for name, typ in columns:
            if name not in have:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {typ}"))
    for tbl in (orm.GenerationBatch.__table__, orm.GenerationChunk.__table__, orm.QuestionVerification.__table__):
        tbl.create(conn, checkfirst=True)
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_questions_content_hash ON questions (content_hash)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_questions_generation_batch_id ON questions (generation_batch_id)"))
    # data: labels, defaults, renamed uncertainty flag; hashes for duplicate detection
    conn.execute(text("UPDATE questions SET record_label = CASE origin WHEN 'textbook_generated' THEN 'SYNTHETIC_BENCHMARK_QUESTION' "
                      "WHEN 'exam_extracted' THEN 'SOURCE_EXAM_QUESTION' ELSE 'MANUAL_QUESTION' END WHERE record_label IS NULL"))
    conn.execute(text("UPDATE questions SET verification_status = 'unverified' WHERE verification_status IS NULL"))
    conn.execute(text("UPDATE questions SET generation_config = '{}' WHERE generation_config IS NULL"))
    conn.execute(text("UPDATE questions SET visual_refs = '[]' WHERE visual_refs IS NULL"))
    conn.execute(text("UPDATE questions SET flags = REPLACE(flags, '\"reference_uncertain\"', '\"ANSWER_UNCERTAIN\"') "
                      "WHERE flags LIKE '%reference_uncertain%'"))
    conn.execute(text("UPDATE benchmark_suites SET category = 'mixed' WHERE category IS NULL"))
    from .dataset.validation import content_hash

    for qid, qtext in conn.execute(text("SELECT id, question_text FROM questions WHERE content_hash IS NULL")).fetchall():
        conn.execute(text("UPDATE questions SET content_hash = :h WHERE id = :i"), {"h": content_hash(qtext or ""), "i": qid})


def _m3_acceptance_evidence(conn) -> None:  # noqa: ANN001
    """Per-response acceptance evidence and human review status (additive only)."""
    def cols(table: str) -> set[str]:
        return {r[1] for r in conn.execute(text(f"PRAGMA table_info({table})"))}

    have = cols("model_responses")
    add = [
        ("started_at", "DATETIME"),
        ("finished_at", "DATETIME"),
        ("inference_provider", "VARCHAR(40)"),
        ("n_ctx", "INTEGER"),
        ("generation_settings", "JSON DEFAULT '{}'"),
        ("real_inference", "BOOLEAN DEFAULT 0 NOT NULL"),
        ("review_status", "VARCHAR(20) DEFAULT 'pending' NOT NULL"),
        ("review_comment", "TEXT"),
        ("reviewed_at", "DATETIME"),
    ]
    for name, typ in add:
        if name not in have:
            conn.execute(text(f"ALTER TABLE model_responses ADD COLUMN {name} {typ}"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_model_responses_review_status ON model_responses (review_status)"))


MIGRATIONS: list[Migration] = [
    (1, "initial schema", _m1_initial),
    (2, "free local model dataset generation", _m2_free_model_generation),
    (3, "per-response acceptance evidence and human review status", _m3_acceptance_evidence),
]


def current_schema_version(engine: Engine | None = None) -> int:
    engine = engine or get_engine()
    with engine.begin() as conn:
        conn.execute(
            text("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL, applied_at TEXT, description TEXT)")
        )
        v = conn.execute(text("SELECT MAX(version) FROM schema_version")).scalar()
        return int(v or 0)


def migrate(backup: bool = True) -> int:
    engine = get_engine()
    current = current_schema_version(engine)
    pending = [m for m in MIGRATIONS if m[0] > current]
    if not pending:
        return current
    if backup and db_path().exists() and current > 0:
        bdir = data_dir() / "backups"
        bdir.mkdir(exist_ok=True)
        stamp = utcnow().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(db_path(), bdir / f"nexora_eval-v{current}-{stamp}.sqlite3")
    for version, desc, fn in pending:
        log.info("Applying migration %s: %s", version, desc)
        with engine.begin() as conn:
            fn(conn)
            conn.execute(
                text("INSERT INTO schema_version (version, applied_at, description) VALUES (:v, :t, :d)"),
                {"v": version, "t": utcnow().isoformat(), "d": desc},
            )
    return pending[-1][0]


def backup_database(dest_dir: Path | None = None) -> Path:
    """Consistent online backup using SQLite's backup API."""
    import sqlite3

    dest_dir = dest_dir or data_dir() / "backups"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"nexora_eval-manual-{utcnow().strftime('%Y%m%d-%H%M%S')}.sqlite3"
    src = sqlite3.connect(db_path())
    dst = sqlite3.connect(dest)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    return dest
