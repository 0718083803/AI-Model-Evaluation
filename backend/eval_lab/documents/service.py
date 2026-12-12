"""Document library: scanning, processing jobs, permission policy."""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import PROJECT_MARKER, PROJECT_ROOT, get_settings, update_settings
from ..db import session_scope
from ..jobs import JobContext, handler
from ..orm import Document, DocumentClassification, DocumentProvenance, ExtractedPage, audit
from .classify import classify
from .extract import SUPPORTED_EXTS, extract

log = logging.getLogger(__name__)
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "$RECYCLE.BIN", "System Volume Information"}


def sha256_file(path: Path, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(chunk):
            h.update(b)
    return h.hexdigest()


def _resolve_existing_dir(root: str) -> Path:
    p = Path(str(root)).expanduser()
    if not p.is_absolute():
        raise ValueError("Folder path must be absolute")
    try:
        p = p.resolve(strict=True)
    except OSError as e:
        raise ValueError(f"Cannot access folder {p}: {e.__class__.__name__}") from e
    if not p.is_dir():
        raise ValueError(f"Not a folder: {p}")
    project = PROJECT_ROOT.resolve()
    if p == project or project in p.parents:
        raise ValueError("Refusing to scan the application's own folder")
    return p


def _is_within(p: Path, root: Path) -> bool:
    return p == root or root in p.parents


def allowed_document_roots() -> list[Path]:
    """Resolved, currently accessible permitted roots. Invalid entries are ignored safely."""
    out: list[Path] = []
    for r in get_settings().document_roots:
        try:
            out.append(_resolve_existing_dir(r))
        except (ValueError, OSError):
            continue
    return out


def validate_root(root: str, *, require_allowed: bool = False) -> Path:
    """Resolve and validate a scan folder. Symlinks and ``..`` are resolved before any checks."""
    p = _resolve_existing_dir(root)
    if require_allowed and not any(_is_within(p, r) for r in allowed_document_roots()):
        raise ValueError(
            "This folder is not a permitted document root. Add it explicitly under "
            "Settings → Permitted document folders before scanning."
        )
    return p


def add_document_root(root: str) -> list[str]:
    p = _resolve_existing_dir(root)
    s = get_settings()
    roots = list(s.document_roots)
    known = set()
    for r in roots:
        try:
            known.add(_resolve_existing_dir(r))
        except (ValueError, OSError):
            continue
    if p not in known:
        roots.append(str(p))
    update_settings({"document_roots": roots})
    return roots


def remove_document_root(root: str) -> list[str]:
    s = get_settings()
    try:
        target = Path(str(root)).expanduser().resolve()
    except OSError:
        target = Path(str(root)).expanduser()
    keep = []
    for r in s.document_roots:
        try:
            if Path(r).expanduser().resolve() == target:
                continue
        except OSError:
            if r == str(root):
                continue
        keep.append(r)
    update_settings({"document_roots": keep})
    return keep


def iter_candidate_files(root: Path) -> Iterator[Path]:
    project = PROJECT_ROOT.resolve()
    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        d = Path(dirpath)
        # never descend into this application's own directory, linked/junctioned dirs, or dirs
        # that resolve outside the permitted root (symlink or traversal escape).
        keep = []
        for name in dirnames:
            sub = (d / name)
            if name in SKIP_DIRS or name.startswith("."):
                continue
            if sub.is_symlink() or getattr(sub, "is_junction", lambda: False)():
                continue
            try:
                rp = sub.resolve()
            except OSError:
                continue
            if rp == project or not _is_within(rp, root) or (sub / PROJECT_MARKER).exists():
                continue
            keep.append(name)
        dirnames[:] = keep
        for fn in filenames:
            f = d / fn
            if f.suffix.lower() not in SUPPORTED_EXTS or f.is_symlink():
                continue
            try:
                if not _is_within(f.resolve(), root):
                    continue
            except OSError:
                continue
            yield f


PERMITTED_STATES = {"PERMISSION_GRANTED", "ORIGINAL_USER_CREATED", "PUBLIC_DOMAIN", "OTHER_VERIFIED_LICENCE"}


def check_local_operation(prov: DocumentProvenance | None, operation: str) -> dict[str, Any]:
    """Decide whether a local processing operation (extraction/adaptation) may proceed.

    Returns {"allowed": bool, "flagged": bool, "reason": str}. Public accessibility is never
    treated as permission.
    """
    field = {"question_extraction": "extraction_permitted", "adaptation": "adaptation_permitted"}[operation]
    explicit = getattr(prov, field) if prov else None
    status = prov.permission_status if prov else "UNKNOWN"
    if explicit is True or status in PERMITTED_STATES:
        return {"allowed": True, "flagged": False, "reason": "permitted"}
    if explicit is False or status == "RESTRICTED":
        return {"allowed": False, "flagged": True, "reason": f"{operation} is not permitted for this document ({status})"}
    policy = get_settings().local_permission_policy
    if policy == "strict":
        return {"allowed": False, "flagged": True, "reason": f"Permission unclear ({status}); strict policy blocks {operation}"}
    return {
        "allowed": True, "flagged": True,
        "reason": f"Permission unclear ({status}). Allowed for private local research only; output is flagged and must not be redistributed.",
    }


# Benchmark-question creation is stricter than other local processing: whatever the
# local_permission_policy setting says, a question may only be created from (or added to a benchmark
# from) a document whose permission record allows that use.
#   UNKNOWN / PERMISSION_PENDING   -> blocked (permission unknown)
#   PUBLIC_DOWNLOAD_ONLY           -> blocked unless the use is explicitly recorded as permitted
#   RESTRICTED                     -> blocked unless the use is explicitly recorded as permitted
#   PERMISSION_GRANTED             -> only the uses explicitly recorded as granted
#   ORIGINAL_USER_CREATED / PUBLIC_DOMAIN / OTHER_VERIFIED_LICENCE -> allowed unless a use is recorded as not permitted
BENCHMARK_USES = {"adaptation": "adaptation_permitted", "extraction": "extraction_permitted"}
OPEN_STATES = {"ORIGINAL_USER_CREATED", "PUBLIC_DOMAIN", "OTHER_VERIFIED_LICENCE"}


def check_benchmark_use(prov: DocumentProvenance | None, use: str) -> dict[str, Any]:
    """Decide whether benchmark questions may be created from a document.

    ``use``: "adaptation" (writing new questions from a textbook) or "extraction" (taking original
    exam questions and drafting answer keys for them). Never changes the permission record.
    Returns {"allowed", "reason", "status"}.
    """
    field = BENCHMARK_USES[use]
    status = (prov.permission_status if prov else None) or "UNKNOWN"
    explicit = getattr(prov, field) if prov else None
    label = "adapting this document into new questions" if use == "adaptation" else "extracting questions/answer keys from this document"
    if explicit is False:
        return {"allowed": False, "status": status, "reason": f"The permission record says {label} is not permitted."}
    if status in ("UNKNOWN", "PERMISSION_PENDING"):
        return {"allowed": False, "status": status,
                "reason": f"Permission is unknown ({status}). Benchmark question creation from this document is blocked "
                          "until its permission record allows it. Classification and metadata remain available."}
    if status in ("PUBLIC_DOWNLOAD_ONLY", "RESTRICTED", "PERMISSION_GRANTED"):
        if explicit is True:
            return {"allowed": True, "status": status, "reason": f"{label} is explicitly recorded as permitted"}
        why = {"PUBLIC_DOWNLOAD_ONLY": "Being publicly downloadable does not grant permission to extract, adapt or redistribute.",
               "RESTRICTED": "The document is restricted and this use is not recorded as allowed.",
               "PERMISSION_GRANTED": "Permission was granted, but not explicitly for this use."}[status]
        return {"allowed": False, "status": status, "reason": f"{why} Record the specific permission first."}
    if status in OPEN_STATES:
        return {"allowed": True, "status": status, "reason": f"permitted ({status})"}
    return {"allowed": False, "status": status, "reason": f"Unrecognised permission status {status}"}


def scan_folder(root: str, ctx: JobContext | None = None) -> dict[str, Any]:
    rootp = validate_root(root, require_allowed=True)
    files = list(iter_candidate_files(rootp))
    new = updated = unchanged = 0
    hashes_seen: dict[str, str] = {}
    for i, f in enumerate(files):
        if ctx:
            ctx.check_cancelled()
            ctx.update(i, len(files), f"Hashing {f.name}")
        st = f.stat()
        with session_scope() as s:
            doc = s.scalar(select(Document).where(Document.path == str(f)))
            if doc and doc.size_bytes == st.st_size and abs(doc.mtime - st.st_mtime) < 1e-3:
                unchanged += 1
                hashes_seen.setdefault(doc.sha256, doc.id)
                continue
            digest = sha256_file(f)
            dup = s.scalar(select(Document).where(Document.sha256 == digest, Document.path != str(f)))
            if doc is None:
                doc = Document(path=str(f), library_root=str(rootp), filename=f.name, ext=f.suffix.lower(),
                               size_bytes=st.st_size, sha256=digest, mtime=st.st_mtime)
                s.add(doc)
                s.flush()
                s.add(DocumentProvenance(document_id=doc.id, original_source=str(f)))
                new += 1
            else:
                doc.size_bytes, doc.sha256, doc.mtime = st.st_size, digest, st.st_mtime
                doc.extraction_status = "pending"
                updated += 1
            doc.duplicate_of = dup.id if dup else None
    with session_scope() as s:
        audit(s, "documents.scan", details={"root": str(rootp), "files": len(files), "new": new, "updated": updated})
    return {"root": str(rootp), "files": len(files), "new": new, "updated": updated, "unchanged": unchanged}


def process_document(doc_id: str, force: bool = False) -> dict[str, Any]:
    with session_scope() as s:
        doc = s.get(Document, doc_id)
        if doc is None:
            raise ValueError("document not found")
        if doc.extraction_status in ("extracted",) and not force:
            return {"skipped": True}
        path = Path(doc.path)
        filename = doc.filename
        # Re-verify the file is unchanged and still resolves inside its scanned folder.
        try:
            resolved = path.resolve(strict=True)
        except OSError:
            doc.extraction_status, doc.extraction_error = "failed", "File no longer exists at original location"
            return {"error": "missing"}
        try:
            root = Path(doc.library_root).resolve() if doc.library_root else None
        except OSError:
            root = None
        if root is not None and not _is_within(resolved, root):
            doc.extraction_status = "failed"
            doc.extraction_error = "File no longer resolves inside its permitted document folder"
            return {"error": "escaped_root"}
        path = resolved
    res = extract(path)
    with session_scope() as s:
        doc = s.get(Document, doc_id)
        assert doc is not None
        for pg in list(doc.pages):
            s.delete(pg)
        s.flush()
        for pt in res.pages:
            s.add(ExtractedPage(document_id=doc.id, page_number=pt.page_number, text=pt.text,
                                char_count=len(pt.text), method=pt.method, image_count=pt.image_count,
                                ocr_confidence=pt.ocr_confidence))
        doc.page_count = res.page_count
        doc.text_kind = res.text_kind
        doc.extraction_status = res.status
        doc.extraction_error = res.error
        prop = classify(filename, [p.text for p in res.pages], res.page_count)
        # keep any manual classification as current; add the machine proposal only if none is manual
        has_manual = any(c.method == "manual" for c in doc.classifications)
        if not has_manual:
            s.add(DocumentClassification(
                document_id=doc.id, doc_type=prop.doc_type, title=prop.title, subject=prop.subject, level=prop.level,
                exam_board=prop.exam_board, exam_year=prop.exam_year, paper_number=prop.paper_number,
                publisher=prop.publisher, author=prop.author, language=prop.language,
                field_confidence=prop.field_confidence, evidence=prop.evidence, confidence=prop.confidence, method="rules",
            ))
        return {"status": res.status, "doc_type": prop.doc_type, "confidence": prop.confidence}


@handler("documents.scan_and_process")
def _job_scan_and_process(ctx: JobContext) -> dict[str, Any]:
    summary = scan_folder(ctx.params["root"], ctx)
    with session_scope() as s:
        ids = [d.id for d in s.scalars(select(Document).where(Document.extraction_status == "pending"))]
    for i, did in enumerate(ids):
        ctx.check_cancelled()
        with session_scope() as s:
            name = s.get(Document, did).filename  # type: ignore[union-attr]
        ctx.update(i, len(ids), f"Extracting & classifying {name} ({i + 1}/{len(ids)})", force=True)
        try:
            process_document(did)
        except Exception as e:  # one bad file must not stop the batch
            log.exception("process failed for %s", did)
            with session_scope() as s:
                d = s.get(Document, did)
                if d:
                    d.extraction_status, d.extraction_error = "failed", str(e)
    summary["processed"] = len(ids)
    summary["message"] = f"Scanned {summary['files']} files; processed {len(ids)}"
    return summary


@handler("documents.reprocess")
def _job_reprocess(ctx: JobContext) -> dict[str, Any]:
    ids = ctx.params["document_ids"]
    for i, did in enumerate(ids):
        ctx.check_cancelled()
        ctx.update(i, len(ids), f"Reprocessing {i + 1}/{len(ids)}", force=True)
        process_document(did, force=True)
    return {"processed": len(ids)}


def current_classification(doc: Document) -> DocumentClassification | None:
    return doc.classifications[-1] if doc.classifications else None


def document_text(session: Session, doc_id: str, pages: list[int] | None = None) -> list[ExtractedPage]:
    q = select(ExtractedPage).where(ExtractedPage.document_id == doc_id).order_by(ExtractedPage.page_number)
    if pages:
        q = q.where(ExtractedPage.page_number.in_(pages))
    return list(session.scalars(q))
