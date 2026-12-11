r"""Real local inference check with an installed GGUF model (default: the verified Qwen2.5-0.5B file).

Runs in an ISOLATED data folder (data\real_inference_check) so the user's library and database are
not modified. The model file is registered in place (no copy) and its SHA-256 is re-verified.
Sources are short ORIGINAL passages written for this test and recorded as ORIGINAL_USER_CREATED;
the "exam paper" is a practice paper written for testing, not an official examination.

Usage:
    backend\.venv\Scripts\python.exe scripts\real_inference_check.py [--model PATH] [--allow-foreign-runtime]

Exits early (no model started) if the conservative resource gate refuses.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data" / "real_inference_check"
os.environ["NEXORA_DATA_DIR"] = str(WORK)
sys.path.insert(0, str(ROOT / "backend"))

DEFAULT_MODEL = ROOT / "data" / "models" / "Qwen__Qwen2.5-0.5B-Instruct-GGUF" / "qwen2.5-0.5b-instruct-q4_k_m.gguf"
EXPECTED_SHA = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"

TEXTBOOK_PAGES = [
    "Unit 3 Water in living things\n\n"
    "Every living cell needs water. Water dissolves many substances, so blood and cell sap can carry food, "
    "salts and waste from one place to another. Plants take in water from the soil through root hairs by osmosis. "
    "The water moves up the stem inside narrow tubes called xylem vessels and reaches the leaves.\n\n"
    "In the leaves, water evaporates from the cells and escapes as water vapour through tiny pores called stomata. "
    "This loss of water vapour from the leaves is called transpiration. Transpiration pulls more water up the xylem "
    "and also cools the leaves. It is faster on hot, dry and windy days, and slower when the air is humid or still.",
    "Unit 4 Speed and distance\n\n"
    "Speed tells us how far an object travels in a unit of time. Average speed is calculated by dividing the total "
    "distance travelled by the total time taken: speed = distance / time. If distance is measured in metres and time "
    "in seconds, speed is in metres per second (m/s).\n\n"
    "For example, a cyclist who travels 600 metres in 120 seconds has an average speed of 600 / 120 = 5 m/s. "
    "To find the distance travelled, multiply the speed by the time: distance = speed x time.",
]
EXAM_PAGE = (
    "Practice Paper for software testing (not an official examination)\n"
    "Integrated Science Paper 2\nNovember 2026\nSECTION A\n"
    "1. (a) Define the term transpiration. [2]\n"
    "(b) State two conditions that make transpiration faster. [2]\n"
    "2. A car travels 150 metres in 10 seconds. Calculate its average speed. [3]\n"
    "3. Name the parts labelled P and Q in Figure 3.1. [2]\n"
    "4. Which vessels carry water up the stem of a plant?\nA Phloem\nB Xylem\nC Stomata\nD Root hairs\n"
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=str(DEFAULT_MODEL))
    ap.add_argument("--allow-foreign-runtime", action="store_true",
                    help="start even if another llama-server/Ollama runner is running (not recommended)")
    ap.add_argument("--n-ctx", type=int, default=4096)
    ap.add_argument("--use-running-server", metavar="URL",
                    help="reuse an already-running llama-server (e.g. http://127.0.0.1:64640) that has this exact model "
                         "file loaded, instead of starting a second model process")
    args = ap.parse_args()

    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    user_settings = json.loads((ROOT / "data" / "settings.json").read_text(encoding="utf-8"))

    from nexora_eval.config import GenerationDefaults, update_settings
    from nexora_eval.dataset import batches
    from nexora_eval.dataset.service import import_exam_questions
    from nexora_eval.dataset.validation import latest_answer, latest_rubric
    from nexora_eval.db import migrate, session_scope
    from nexora_eval.jobs import JobContext
    from nexora_eval.modellab import service as ms
    from nexora_eval.modellab.compat import hardware_info
    from nexora_eval.modellab.resources import ResourceBlocked
    from nexora_eval.orm import (Document, DocumentClassification, DocumentProvenance, ExtractedPage, GenerationBatch,
                                 Question)
    from nexora_eval.providers.base import ProviderCancelled
    from nexora_eval.providers.llamacpp import loaded_models

    migrate()
    update_settings({"llama_server_path": user_settings.get("llama_server_path", ""), "models_dir": str(WORK / "models")})
    report: dict = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "hardware_before": hardware_info(), "steps": {}}

    def step(name: str, data: dict) -> None:
        report["steps"][name] = data
        print(f"\n== {name}\n{json.dumps(data, indent=2, default=str)[:3000]}", flush=True)

    # 1. register + verify the file in place
    with session_scope() as s:
        m = ms.register_gguf(s, Path(args.model), source_type="local_import", name="Qwen2.5 0.5B Instruct Q4_K_M",
                             licence="apache-2.0", expected_sha256=EXPECTED_SHA if Path(args.model) == DEFAULT_MODEL else None,
                             compute_hash=True)
        mf = ms.model_file(m)
        mid = m.id
        step("1_model_file", {"path": mf.path, "size_bytes": mf.size_bytes, "sha256": mf.sha256, "status": mf.status,
                              "verification_status": m.verification_status, "architecture": m.architecture,
                              "quantization": m.quantization, "context_length": m.context_length,
                              "parameter_count": m.parameter_count, "chat_template": m.gguf_metadata.get("has_chat_template")})
        if m.verification_status == "failed":
            print("Model file failed verification; stopping.")
            return 2

    params = GenerationDefaults(temperature=0.2, max_tokens=256, n_ctx=args.n_ctx, seed=42)
    shared = None
    if args.use_running_server:
        import httpx
        import psutil
        from nexora_eval.providers.openai_compat import OpenAICompatProvider
        base = args.use_running_server.rstrip("/")
        if not base.startswith(("http://127.0.0.1", "http://localhost")):
            print("Only a local server (127.0.0.1/localhost) may be reused.")
            return 2
        info = httpx.get(f"{base}/v1/models", timeout=10).json()
        served = info["data"][0]["id"]
        if Path(served).resolve() != Path(args.model).resolve():
            print(f"The running server has a different model loaded: {served}")
            return 2
        port = base.rsplit(":", 1)[-1]
        pid = next((p.pid for p in psutil.process_iter(["name", "cmdline"]) if (p.info["name"] or "").lower().startswith("llama-server")
                    and port in " ".join(p.info["cmdline"] or [])), None)
        shared = {"pid": pid, "proc": psutil.Process(pid) if pid else None}
        prov_shared = OpenAICompatProvider("Qwen2.5 0.5B Instruct Q4_K_M [running llama-server]", f"{base}/v1", served,
                                           is_external=False, send_llamacpp_extras=True)
        batches.PROVIDER_OVERRIDES[mid] = prov_shared
        step("2_resource_gate", {"skipped": "Reusing the llama-server that is already running with this exact model file; "
                                            "no new model process was started.",
                                 "server": base, "server_pid": pid, "server_meta": info["data"][0].get("meta"),
                                 "server_rss_mb": round(shared["proc"].memory_info().rss / 2**20) if shared["proc"] else None,
                                 "ram_available_mb": hardware_info().get("ram_available_mb")})

    def rss() -> int | None:
        try:
            return round(shared["proc"].memory_info().rss / 2**20) if shared and shared["proc"] else None
        except Exception:
            return None

    # 2. resource gate
    with session_scope() as s:
        m = s.get(type(m), mid)
        a = {"allowed": True} if shared else ms.model_start_assessment(m, params, allow_foreign_runtime=args.allow_foreign_runtime)
        if not shared:
            step("2_resource_gate", a)
        if not a["allowed"]:
            print("\nNOT STARTED: the resource safeguard refused to load the model. Free memory / stop other model "
                  "runtimes and run again.")
            (ROOT / "docs" / "real_inference_results.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
            return 3

    try:
        # 3. load + plain test prompt
        with session_scope() as s:
            m = s.get(type(m), mid)
            prov, load_ms = (prov_shared, 0) if shared else ms.provider_for_model(s, m, params, allow_foreign_runtime=args.allow_foreign_runtime)
            res = prov.chat([{"role": "user", "content": "In two sentences, explain what transpiration is to a Form 2 learner."}], params)
            m.verification_status = "test_prompt_ok" if res.text.strip() else "load_ok"
            step("3_load_and_generate", {"load_time_ms": load_ms, "text": res.text, "latency_ms": res.latency_ms,
                                         "ttft_ms": res.ttft_ms, "prompt_tokens": res.prompt_tokens,
                                         "completion_tokens": res.completion_tokens, "tokens_per_s": res.tokens_per_s,
                                         "peak_rss_mb": res.peak_rss_mb or rss(), "finish_reason": res.finish_reason,
                                         "loaded": loaded_models.status()})
            # 4. JSON mode
            jr = prov.chat([{"role": "user", "content": 'Reply with JSON {"capital": ..., "country": "Zimbabwe"}'}],
                           params, json_mode=True)
            try:
                parsed = json.loads(jr.text)
            except ValueError:
                parsed = None
            step("4_json_mode", {"text": jr.text, "parsed": parsed, "valid_json": parsed is not None, "latency_ms": jr.latency_ms})
            # 5. cancellation
            ev = threading.Event()
            threading.Timer(1.0, ev.set).start()
            t0 = time.perf_counter()
            try:
                prov.chat([{"role": "user", "content": "Write a very long story about a river, at least 2000 words."}],
                          GenerationDefaults(**{**params.model_dump(), "max_tokens": 1500}), cancel=ev)
                cancelled = False
            except ProviderCancelled:
                cancelled = True
            step("5_cancellation", {"cancelled": cancelled, "seconds_until_stop": round(time.perf_counter() - t0, 2),
                                    "server_alive_after": (httpx.get(f"{base}/health", timeout=10).status_code == 200) if shared
                                    else loaded_models.status()["alive"]})

        # 6. textbook workflow on an original, permission-cleared source
        with session_scope() as s:
            d = Document(path=str(WORK / "original_notes.txt"), library_root=str(WORK), filename="original_notes.txt", ext=".txt",
                         size_bytes=1, sha256="0" * 64, mtime=0.0, page_count=2, extraction_status="extracted", review_status="approved")
            s.add(d)
            s.flush()
            s.add(DocumentProvenance(document_id=d.id, permission_status="ORIGINAL_USER_CREATED",
                                     notes="Written for the real-inference test of this milestone"))
            s.add(DocumentClassification(document_id=d.id, doc_type="textbook", subject="Integrated Science", level="Form 2", method="manual"))
            for i, t in enumerate(TEXTBOOK_PAGES, 1):
                s.add(ExtractedPage(document_id=d.id, page_number=i, text=t, char_count=len(t), method="text"))
            s.flush()
            tb = batches.create_textbook_batch(s, {"document_id": d.id, "subject": "Integrated Science", "form": "Form 2",
                                                   "settings": {"model_id": mid, "questions_per_passage": 2, "max_tokens": 1024,
                                                                "n_ctx": args.n_ctx, "temperature": 0.3,
                                                                "release_model_after_batch": False,
                                                                "allow_foreign_runtime": args.allow_foreign_runtime}})
            tb_id = tb.id
        t0 = time.perf_counter()
        out = batches._job_batch_run(JobContext(job_id="real-check", params={"batch_id": tb_id}))
        with session_scope() as s:
            b = s.get(GenerationBatch, tb_id)
            qs = s.query(Question).filter_by(generation_batch_id=tb_id).all()
            step("6_textbook_generation", {
                "result": out, "seconds": round(time.perf_counter() - t0, 1),
                "chunks": [{"ref": c.passage_ref, "status": c.status, "error": c.error, "metrics": c.metrics,
                            "structural_issues": c.structural_issues} for c in b.chunks],
                "questions": [{"id": q.id, "label": q.record_label, "type": q.question_type, "difficulty": q.difficulty,
                               "marks": q.marks, "pages": q.source_pages, "text": q.question_text,
                               "answer": (latest_answer(s, q.id).answer_text if latest_answer(s, q.id) else None),
                               "rubric": (latest_rubric(s, q.id).criteria if latest_rubric(s, q.id) else None),
                               "flags": q.flags, "validation": q.validation.get("issues")} for q in qs]})

        # 7. exam answer workflow on a practice paper written for testing
        with session_scope() as s:
            d = Document(path=str(WORK / "practice_paper.txt"), library_root=str(WORK), filename="practice_paper.txt", ext=".txt",
                         size_bytes=1, sha256="1" * 64, mtime=0.0, page_count=1, extraction_status="extracted", review_status="approved")
            s.add(d)
            s.flush()
            s.add(DocumentProvenance(document_id=d.id, permission_status="ORIGINAL_USER_CREATED",
                                     notes="Practice paper written for testing; not an official examination"))
            s.add(DocumentClassification(document_id=d.id, doc_type="exam_paper", subject="Integrated Science", level="Form 2",
                                         paper_number="2", method="manual"))
            s.add(ExtractedPage(document_id=d.id, page_number=1, text=EXAM_PAGE, char_count=len(EXAM_PAGE), method="text"))
            s.flush()
            imp = import_exam_questions(s, d.id)
            ab = batches.create_answer_batch(s, {"document_id": d.id, "settings": {
                "model_id": mid, "max_tokens": 768, "n_ctx": args.n_ctx, "temperature": 0.1, "release_model_after_batch": True,
                "allow_foreign_runtime": args.allow_foreign_runtime}})
            ab_id, exam_doc = ab.id, d.id
        t0 = time.perf_counter()
        out = batches._job_batch_run(JobContext(job_id="real-check-2", params={"batch_id": ab_id}))
        with session_scope() as s:
            b = s.get(GenerationBatch, ab_id)
            qs = s.query(Question).filter_by(source_document_id=exam_doc).all()
            step("7_exam_answer_generation", {
                "import": imp, "result": out, "seconds": round(time.perf_counter() - t0, 1),
                "chunks": [{"ref": c.passage_ref, "status": c.status, "error": c.error, "metrics": c.metrics} for c in b.chunks],
                "questions": [{"number": q.question_number, "sub": q.subquestion_number, "printed_marks": q.marks,
                               "marks_source": q.marks_source, "original_wording": q.question_text, "pages": q.source_pages,
                               "label": q.record_label, "flags": q.flags,
                               "answer": (latest_answer(s, q.id).answer_text if latest_answer(s, q.id) else None),
                               "numeric_answer": (latest_answer(s, q.id).numeric_answer if latest_answer(s, q.id) else None),
                               "correct_option": (latest_answer(s, q.id).correct_option if latest_answer(s, q.id) else None),
                               "rubric": (latest_rubric(s, q.id).criteria if latest_rubric(s, q.id) else None),
                               "validation": [i for i in (q.validation or {}).get("issues", []) if i["severity"] != "info"]}
                              for q in qs]})
        report["server_rss_mb_after"] = rss()
        with session_scope() as s:
            step("8_model_comparison_row", {"rows": batches.generation_model_comparison(s)})
    except ResourceBlocked as e:
        step("blocked", {"reason": str(e)})
        return 3
    finally:
        loaded_models.unload()
        report["hardware_after"] = hardware_info()
        report["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
        (ROOT / "docs" / "real_inference_results.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        print("\nSaved docs/real_inference_results.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
