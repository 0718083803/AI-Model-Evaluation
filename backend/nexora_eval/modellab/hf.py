"""Hugging Face Hub discovery (read-only public API). Only metadata is fetched here;
downloads go through :mod:`downloads` and are restricted to model weight files."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx

from ..secrets import get_secret
from .gguf import QUANT_RE

HF_API = "https://huggingface.co/api"
HF_BASE = "https://huggingface.co"
REPO_RE = re.compile(r"^[A-Za-z0-9][\w.\-]{0,95}/[\w.\-]{1,95}$")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
WEIGHT_EXTS = (".gguf",)  # runnable with the supported runtimes
OTHER_WEIGHT_EXTS = (".safetensors", ".bin", ".pt", ".onnx")


def lfs_sha256(lfs: dict[str, Any] | None) -> str | None:
    """Return the Git-LFS content digest only when it really is a full SHA-256.

    ``lfs.oid`` is *not* interchangeable with ``lfs.sha256`` (Xet-backed files expose a
    different identifier), and an HTTP ETag is never used as a checksum.
    """
    sha = (lfs or {}).get("sha256")
    sha = sha.strip() if isinstance(sha, str) else ""
    return sha.lower() if SHA256_RE.fullmatch(sha) else None


def _headers() -> dict[str, str]:
    tok = get_secret("huggingface_token")
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def _client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(timeout=20, headers=_headers(), transport=transport, follow_redirects=True)


def search_models(query: str, gguf_only: bool = True, limit: int = 30, transport: httpx.BaseTransport | None = None) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"search": query, "limit": min(limit, 100), "sort": "downloads", "direction": -1}
    if gguf_only:
        params["filter"] = "gguf"
    with _client(transport) as c:
        r = c.get(f"{HF_API}/models", params=params)
        r.raise_for_status()
        items = r.json()
    out = []
    for m in items:
        rid = m.get("id") or m.get("modelId")
        tags = m.get("tags") or []
        out.append({
            "repo_id": rid,
            "publisher": rid.split("/")[0] if rid else None,
            "downloads": m.get("downloads"),
            "likes": m.get("likes"),
            "pipeline_tag": m.get("pipeline_tag"),
            "library": m.get("library_name"),
            "has_gguf": "gguf" in tags,
            "licence": next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), None),
            "last_modified": m.get("lastModified"),
            "status": "discoverable",
        })
    return out


def model_details(repo_id: str, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    if not REPO_RE.match(repo_id):
        raise ValueError("Invalid repository id")
    with _client(transport) as c:
        r = c.get(f"{HF_API}/models/{quote(repo_id, safe='/')}", params={"blobs": "true"})
        r.raise_for_status()
        info = r.json()
    card = info.get("cardData") or {}
    tags = info.get("tags") or []
    lic = card.get("license") or next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), None)
    files = []
    for s in info.get("siblings") or []:
        name = s.get("rfilename", "")
        lower = name.lower()
        lfs = s.get("lfs") or {}
        if lower.endswith(WEIGHT_EXTS):
            support = "supported_format"
        elif lower.endswith(OTHER_WEIGHT_EXTS):
            support = "unsupported_format"
        else:
            continue  # configs, scripts, readmes are never offered for download
        m = QUANT_RE.search(name)
        files.append({
            "filename": name,
            "size_bytes": s.get("size") or lfs.get("size"),
            "sha256": lfs_sha256(lfs),
            "quantization": m.group(1).upper() if m else None,
            "format": "gguf" if lower.endswith(".gguf") else lower.rsplit(".", 1)[-1],
            "support": support,
            "split_part": bool(re.search(r"-\d{5}-of-\d{5}\.gguf$", lower)),
            "download_url": f"{HF_BASE}/{repo_id}/resolve/{info.get('sha', 'main')}/{quote(name)}",
        })
    files.sort(key=lambda f: (f["support"] != "supported_format", f["size_bytes"] or 0))
    gguf_meta = info.get("gguf") or {}
    return {
        "repo_id": repo_id,
        "publisher": repo_id.split("/")[0],
        "revision": info.get("sha"),
        "licence": lic,
        "gated": info.get("gated"),
        "pipeline_tag": info.get("pipeline_tag"),
        "base_model": card.get("base_model"),
        "architecture": gguf_meta.get("architecture"),
        "context_length": gguf_meta.get("context_length"),
        "parameter_count": gguf_meta.get("total"),
        "languages": card.get("language"),
        "tags": tags[:40],
        "files": files,
        "card_url": f"{HF_BASE}/{repo_id}",
        "note": "Discoverable/downloadable does not mean it will run on this computer; check the fit estimate and run a test prompt.",
    }


def model_card_text(repo_id: str, revision: str = "main", transport: httpx.BaseTransport | None = None) -> str:
    if not REPO_RE.match(repo_id):
        raise ValueError("Invalid repository id")
    with _client(transport) as c:
        r = c.get(f"{HF_BASE}/{repo_id}/raw/{revision}/README.md")
        if r.status_code == 404:
            return ""
        r.raise_for_status()
        return r.text[:60000]


# ------------------------------------------------------------------ responsible-selection catalogue
#: Architectures the bundled llama.cpp build is known to run. Being a GGUF file is NOT enough:
#: the architecture must be supported by the runtime that will load it.
LLAMACPP_ARCHITECTURES = {
    "llama", "qwen2", "qwen3", "gemma", "gemma2", "gemma3", "phi3", "smollm3", "granite", "olmo2", "stablelm",
    "starcoder2", "mistral3", "exaone", "deepseek2", "internlm2", "minicpm", "cohere2", "falcon",
}
#: A short starting list for Model Laboratory. Details are always fetched live from Hugging Face and
#: every file is assessed; nothing here is downloaded automatically.
CANDIDATE_REPOS = [
    "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
    "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
    "ggml-org/gemma-3-1b-it-GGUF",
    "bartowski/SmolLM2-1.7B-Instruct-GGUF",
    "bartowski/Llama-3.2-1B-Instruct-GGUF",
]


def assess_catalogue_file(details: dict[str, Any], f: dict[str, Any], n_ctx: int = 4096) -> dict[str, Any]:
    """Is there enough information to choose this file responsibly, and will the runtime load it?"""
    from .compat import estimate_fit

    missing = []
    for key, label in (("size_bytes", "file size"), ("sha256", "checksum"), ("quantization", "quantisation")):
        if not f.get(key):
            missing.append(label)
    if not details.get("licence"):
        missing.append("licence")
    arch = details.get("architecture")
    if not arch:
        missing.append("architecture")
    reasons = []
    if f.get("support") != "supported_format":
        reasons.append("not a GGUF file")
    if f.get("split_part"):
        reasons.append("split GGUF (multi-part) files are not supported yet")
    if arch and arch not in LLAMACPP_ARCHITECTURES:
        reasons.append(f"architecture '{arch}' is not on the list known to run with the bundled llama.cpp")
    if details.get("gated"):
        reasons.append("gated repository: you must accept the licence on Hugging Face and add a token")
    compatible = "yes" if arch in LLAMACPP_ARCHITECTURES and not reasons else ("unknown" if not arch else "no")
    meta = {"context_length": details.get("context_length")}
    fit = estimate_fit(f.get("size_bytes"), meta, n_ctx) if f.get("size_bytes") else None
    return {
        "responsible_selection": not missing and not reasons,
        "missing_information": missing, "blocking_reasons": reasons, "runtime_compatible": compatible,
        "estimated_ram_mb": fit.get("estimated_ram_mb") if fit else None, "fit_verdict": fit.get("verdict") if fit else None,
        "licence": details.get("licence"), "author": details.get("publisher"), "repository_url": details.get("card_url"),
        "parameter_count": details.get("parameter_count"), "context_length": details.get("context_length"),
        "quantization": f.get("quantization"), "size_bytes": f.get("size_bytes"), "sha256": f.get("sha256"),
        "note": "Compatibility is a pre-check. A model counts as working only after a real load and test prompt.",
    }
