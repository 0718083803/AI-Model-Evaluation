"""Import the five original subject datasets into a dedicated workspace.

The import is idempotent: rerunning with unchanged files is a no-op. It never freezes,
approves or benchmarks a dataset; approval remains a human action.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from eval_lab.db import get_engine  # noqa: E402
from eval_lab.orm import Dataset, DatasetVersion, Workspace  # noqa: E402
from eval_lab.platform import dataset_service, workspaces  # noqa: E402

DATA = ROOT / "datasets" / "five_subject"
VERSION = "1.0.0"
WORKSPACE_NAME = "Nexora Five-Subject Benchmarks"
SUBJECTS = ("mathematics", "english", "geography", "history", "chemistry")


def fields():
    meta = ["subject", "topic", "difficulty", "question_type", "max_marks", "rubric",
            "reference_explanation", "evaluation", "provenance", "verification_status",
            "review_status", "verification_note", "dataset_version"]
    out = [{"source": "id", "target": "record_id", "role": "id"},
           {"source": "question", "target": "question", "role": "input", "required": True},
           {"source": "reference_answer", "target": "answer", "role": "reference", "required": True},
           {"source": "split", "role": "split"}]
    out += [{"source": k, "target": k, "role": "metadata"} for k in meta]
    return out


def ensure_workspace(session: Session) -> Workspace:
    ws = session.scalar(select(Workspace).where(Workspace.name == WORKSPACE_NAME))
    if ws is None:
        ws = workspaces.create(session, WORKSPACE_NAME,
                               "Five independent ZIMSEC-aligned subject benchmarks. Questions await human approval.",
                               kind="education")
    return ws


def main():
    engine = get_engine()
    results = []
    with Session(engine) as session:
        ws = ensure_workspace(session)
        ws_id = ws.id
        for slug in SUBJECTS:
            qpath = DATA / slug / f"questions.v{VERSION}.json"
            card = json.loads((DATA / slug / "card.json").read_text(encoding="utf-8"))
            raw = qpath.read_bytes()
            rows = json.loads(raw.decode("utf-8"))
            sha = hashlib.sha256(raw).hexdigest()
            name = f"Nexora {card['subject']} Benchmark"
            ds = session.scalar(select(Dataset).where(Dataset.workspace_id == ws.id, Dataset.name == name))
            latest = None
            if ds is not None:
                latest = session.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == ds.id)
                                        .order_by(DatasetVersion.version.desc()))
            if latest is not None and (latest.source or {}).get("sha256") == sha:
                results.append((card["subject"], "already imported", latest.id, latest.record_count, latest.status))
                continue
            out = dataset_service.import_version(
                session, workspace_id=ws.id, dataset_id=ds.id if ds else None, dataset_name=name,
                task_type="qa", filename=qpath.name, data=raw, fields=fields(),
                description=("Original 50-question ZIMSEC-aligned evaluation set. Structural checks only; "
                             "all records await independent human review before freezing."),
                evaluation={"method": "normalized_match", "max_score": 1.0},
                instruction="Answer the question accurately and concisely. Show working where the question requires it.",
                require_reference=True, deduplicate=True,
            )
            session.commit()
            results.append((card["subject"], "imported", out["version_id"], out["imported"], "ready"))
        session.commit()
    print(f"Workspace: {WORKSPACE_NAME} ({ws_id})")
    for subject, action, vid, count, status in results:
        print(f"{subject:12s} {action:15s} version_id={vid} records={count} status={status}")
    print("No dataset was frozen or approved. Human review is required before benchmarking.")


if __name__ == "__main__":
    main()
