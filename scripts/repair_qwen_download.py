r"""One-off: repair the quarantined Qwen2.5-0.5B-Instruct Q4_K_M download in place and register it.

Runs the same code as the `models.repair_download` job, but directly (so a running app instance
does not pick the job up). Usage:  backend\.venv\Scripts\python.exe scripts\repair_qwen_download.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from nexora_eval.db import migrate, session_scope  # noqa: E402
from nexora_eval.modellab import service as svc  # noqa: E402
from nexora_eval.orm import Job  # noqa: E402

JOB_ID = "job_f294cdf929b4489da8a0"  # the failed (checksum-mismatch) download job

migrate()
with session_scope() as s:
    p = dict(s.get(Job, JOB_ID).params)
target = svc.download_target(p["filename"], p["repo_id"])
print("target", target, flush=True)


class Ctx:
    params = p

    def update(self, progress=None, total=None, message=None, force=False):
        if message and (int(progress or 0) // (32 << 20)) != getattr(self, "_last", -1):
            self._last = int(progress or 0) // (32 << 20)
            print(message, flush=True)

    def cancelled(self):
        return False


# bytes before 134,437,260 came from a single writer; start just below at a 4 MB boundary
res = svc.repair_download(Ctx(), p["url"], target, p["sha256"], int(p["size_bytes"]), start_offset=134_217_728)
with session_scope() as s:
    m = svc.register_gguf(s, target, source_type="huggingface", name="Qwen2.5 0.5B Instruct Q4_K_M", managed=True,
                          repo_id=p["repo_id"], source_url=p["url"], licence=p.get("licence") or "apache-2.0",
                          expected_sha256=p["sha256"].lower(), compute_hash=True,
                          provenance={"url": p["url"], "repo_id": p["repo_id"], "revision": p.get("revision"),
                                      "download_job": JOB_ID, "sha256_verified": True, "repaired": res})
    res["model_id"] = m.id
    res["verification_status"] = m.verification_status
print(json.dumps(res, indent=2, default=str))
