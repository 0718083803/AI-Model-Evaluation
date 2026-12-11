"""Pure-Python GGUF header reader. Reads metadata only; never executes anything."""
from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Any, BinaryIO

FTYPE = {
    0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0", 8: "Q5_0", 9: "Q5_1", 10: "Q2_K", 11: "Q3_K_S",
    12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M", 16: "Q5_K_S", 17: "Q5_K_M", 18: "Q6_K",
    19: "IQ2_XXS", 20: "IQ2_XS", 21: "Q2_K_S", 22: "IQ3_XS", 23: "IQ3_XXS", 24: "IQ1_S", 25: "IQ4_NL",
    26: "IQ3_S", 27: "IQ3_M", 28: "IQ2_S", 29: "IQ2_M", 30: "IQ4_XS", 31: "IQ1_M", 32: "BF16",
    36: "TQ1_0", 37: "TQ2_0",
}
QUANT_RE = re.compile(r"(IQ[1-4]_(?:XXS|XS|S|M|NL)|Q[2-8]_K(?:_[SML])?|Q[4-8]_[01]|BF16|F16|F32|TQ[12]_0)", re.I)

_SCALARS = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
MAX_KEEP_ARRAY = 64  # long arrays (tokenizer vocab) are skipped, only their length is kept


class GGUFError(Exception):
    pass


def _read(f: BinaryIO, fmt: str) -> Any:
    size = struct.calcsize(fmt)
    b = f.read(size)
    if len(b) != size:
        raise GGUFError("Unexpected end of file")
    return struct.unpack(fmt, b)[0]


def _string(f: BinaryIO, v1: bool) -> str:
    n = _read(f, "<I" if v1 else "<Q")
    if n > 1 << 24:
        raise GGUFError("Implausible string length")
    return f.read(n).decode("utf-8", "replace")


def _value(f: BinaryIO, t: int, v1: bool) -> Any:
    if t in _SCALARS:
        return _read(f, _SCALARS[t])
    if t == 8:
        return _string(f, v1)
    if t == 9:
        et = _read(f, "<I")
        n = _read(f, "<I" if v1 else "<Q")
        if n > 1 << 26:
            raise GGUFError("Implausible array length")
        if et in _SCALARS and n > MAX_KEEP_ARRAY:
            f.seek(struct.calcsize(_SCALARS[et]) * n, 1)
            return {"_array_len": n}
        vals = [_value(f, et, v1) for _ in range(n)]
        return vals if n <= MAX_KEEP_ARRAY else {"_array_len": n}
    raise GGUFError(f"Unknown GGUF value type {t}")


def read_gguf(path: str | Path, read_tensors: bool = True) -> dict[str, Any]:
    p = Path(path)
    with open(p, "rb") as f:
        if f.read(4) != b"GGUF":
            raise GGUFError("Not a GGUF file (bad magic)")
        version = _read(f, "<I")
        if version not in (1, 2, 3):
            raise GGUFError(f"Unsupported GGUF version {version}")
        v1 = version == 1
        n_tensors = _read(f, "<I" if v1 else "<Q")
        n_kv = _read(f, "<I" if v1 else "<Q")
        if n_kv > 100000 or n_tensors > 1000000:
            raise GGUFError("Implausible header counts")
        kv: dict[str, Any] = {}
        for _ in range(n_kv):
            key = _string(f, v1)
            t = _read(f, "<I")
            kv[key] = _value(f, t, v1)
        params = None
        if read_tensors:
            total = 0
            for _ in range(n_tensors):
                _string(f, v1)
                nd = _read(f, "<I")
                prod = 1
                for _d in range(nd):
                    prod *= _read(f, "<I" if v1 else "<Q")
                _read(f, "<I")  # ggml type
                _read(f, "<Q")  # offset
                total += prod
            params = total
    arch = kv.get("general.architecture")
    ft = kv.get("general.file_type")
    quant = FTYPE.get(ft) if isinstance(ft, int) else None
    if not quant:
        m = QUANT_RE.search(p.name)
        quant = m.group(1).upper() if m else None
    a = arch or ""
    return {
        "gguf_version": version,
        "architecture": arch,
        "name": kv.get("general.name"),
        "organization": kv.get("general.organization"),
        "licence": kv.get("general.license"),
        "quantization": quant,
        "file_type": ft,
        "parameter_count": params,
        "context_length": kv.get(f"{a}.context_length"),
        "n_layer": kv.get(f"{a}.block_count"),
        "n_embd": kv.get(f"{a}.embedding_length"),
        "n_head": kv.get(f"{a}.attention.head_count"),
        "n_head_kv": kv.get(f"{a}.attention.head_count_kv"),
        "has_chat_template": "tokenizer.chat_template" in kv,
        "tensor_count": n_tensors,
        "kv": {k: v for k, v in kv.items() if not k.startswith("tokenizer.ggml.") and k != "tokenizer.chat_template"},
    }


def write_test_gguf(path: str | Path, arch: str = "llama", ftype: int = 15, n_ctx: int = 4096) -> None:
    """Writes a tiny metadata-only GGUF v3 file (for tests). It is not a runnable model."""

    def s(x: str) -> bytes:
        b = x.encode()
        return struct.pack("<Q", len(b)) + b

    kvs = [
        (s("general.architecture"), 8, s(arch)),
        (s("general.name"), 8, s("Test Model")),
        (s("general.file_type"), 4, struct.pack("<I", ftype)),
        (s(f"{arch}.context_length"), 4, struct.pack("<I", n_ctx)),
        (s(f"{arch}.block_count"), 4, struct.pack("<I", 2)),
        (s(f"{arch}.embedding_length"), 4, struct.pack("<I", 64)),
        (s(f"{arch}.attention.head_count"), 4, struct.pack("<I", 4)),
        (s(f"{arch}.attention.head_count_kv"), 4, struct.pack("<I", 2)),
        (s("tokenizer.ggml.tokens"), 9, struct.pack("<I", 8) + struct.pack("<Q", 3) + s("a") + s("b") + s("c")),
    ]
    with open(path, "wb") as f:
        f.write(b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 1) + struct.pack("<Q", len(kvs)))
        for k, t, v in kvs:
            f.write(k + struct.pack("<I", t) + v)
        f.write(s("token_embd.weight") + struct.pack("<I", 2) + struct.pack("<QQ", 64, 100) + struct.pack("<I", 0) + struct.pack("<Q", 0))
