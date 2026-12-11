r"""Write reports/QWEN_0.5B_SMOKE_TEST_V1_REPORT.md from a completed experiment.

Usage:
    backend\.venv\Scripts\python.exe scripts\generate_smoke_report.py [--experiment-id exp_...]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import func, select  # noqa: E402

from nexora_eval.db import session_scope  # noqa: E402
from nexora_eval.evaluation.smoke_specs import DATASET_NAME  # noqa: E402
from nexora_eval.orm import BenchmarkSuite, BenchmarkVersion, Experiment  # noqa: E402
from nexora_eval.reports.markdown import smoke_markdown  # noqa: E402

OUT = ROOT / "reports" / f"{DATASET_NAME}_REPORT.md"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment-id")
    args = ap.parse_args()
    with session_scope() as session:
        if args.experiment_id:
            exp = session.get(Experiment, args.experiment_id)
        else:
            suite = session.scalar(select(BenchmarkSuite).where(func.lower(BenchmarkSuite.name) == DATASET_NAME.lower()))
            if not suite:
                raise SystemExit("Smoke benchmark not found; run scripts/create_smoke_dataset.py first")
            vids = [v.id for v in suite.versions if v.status == "published"]
            candidates = [e for e in session.scalars(select(Experiment).order_by(Experiment.created_at.desc()))
                          if set(vids) & set(e.benchmark_version_ids)]
            exp = candidates[0] if candidates else None
        if exp is None:
            raise SystemExit("No experiment found")
        text = smoke_markdown(session, exp)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(text, encoding="utf-8")
        print(f"{OUT}\nexperiment={exp.id} status={exp.status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
