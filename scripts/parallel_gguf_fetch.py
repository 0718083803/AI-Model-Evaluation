"""Fetch a GGUF file over parallel HTTP range requests and verify its SHA-256.

Used when a single-connection download is throttled. Every range comes from the same pinned URL;
the assembled file is accepted only if its full SHA-256 and size match the expected values.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx

CHUNK_RETRIES = 5


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def fetch_range(client: httpx.Client, url: str, start: int, end: int, dest: Path) -> int:
    expected = end - start + 1
    if dest.exists() and dest.stat().st_size == expected:
        return expected
    last = None
    for attempt in range(CHUNK_RETRIES):
        try:
            with client.stream("GET", url, headers={"Range": f"bytes={start}-{end}"}) as r:
                if r.status_code != 206:
                    raise RuntimeError(f"HTTP {r.status_code} for bytes {start}-{end}")
                tmp = dest.with_suffix(dest.suffix + ".tmp")
                with tmp.open("wb") as f:
                    for block in r.iter_bytes():
                        f.write(block)
                if tmp.stat().st_size != expected:
                    raise RuntimeError(f"short read {tmp.stat().st_size} != {expected}")
                tmp.replace(dest)
                return expected
        except Exception as e:  # noqa: BLE001 - retry any transport failure
            last = e
            time.sleep(2 ** attempt)
    raise RuntimeError(f"chunk {start}-{end} failed after {CHUNK_RETRIES} attempts: {last}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--sha256", required=True)
    ap.add_argument("--size", required=True, type=int)
    ap.add_argument("--part", type=Path, help="existing sequential prefix to resume from")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--chunk-mb", type=int, default=8)
    args = ap.parse_args()

    output: Path = args.output
    if output.exists():
        print(f"refusing to overwrite existing file: {output}", file=sys.stderr)
        return 2
    prefix = args.part.stat().st_size if args.part and args.part.exists() else 0
    if prefix > args.size:
        print(f"partial prefix is larger than expected size: {prefix} > {args.size}", file=sys.stderr)
        return 2
    if output.parent.exists() is False:
        output.parent.mkdir(parents=True, exist_ok=True)
    staging = output.parent / (output.name + ".chunks")
    staging.mkdir(exist_ok=True)
    chunk = args.chunk_mb * 1024 * 1024
    ranges = []
    start = prefix
    while start < args.size:
        end = min(start + chunk - 1, args.size - 1)
        ranges.append((start, end, staging / f"{start:012d}-{end:012d}.part"))
        start = end + 1
    print(f"prefix={prefix} remaining={args.size - prefix} chunks={len(ranges)} workers={args.workers}")
    t0 = time.monotonic()
    with httpx.Client(timeout=httpx.Timeout(120, connect=30), follow_redirects=True,
                      limits=httpx.Limits(max_connections=args.workers + 4)) as client:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(fetch_range, client, args.url, s, e, d): (s, e) for s, e, d in ranges}
            done = 0
            for fut in as_completed(futures):
                done += fut.result()
                if done // (64 * 1024 * 1024) != (done - fut.result()) // (64 * 1024 * 1024):
                    rate = done / max(1e-9, time.monotonic() - t0) / 1024
                    print(f"fetched {done / 1048576:.1f} MB at {rate:.0f} KB/s", flush=True)

    assembled = output.with_suffix(output.suffix + ".assembling")
    with assembled.open("wb") as out:
        if prefix:
            with args.part.open("rb") as src:
                shutil.copyfileobj(src, out, 8 * 1024 * 1024)
        for _, _, dest in ranges:
            with dest.open("rb") as src:
                shutil.copyfileobj(src, out, 8 * 1024 * 1024)
    size = assembled.stat().st_size
    if size != args.size:
        print(f"assembled size mismatch: {size} != {args.size}", file=sys.stderr)
        return 3
    digest = sha256_file(assembled)
    if digest.lower() != args.sha256.lower():
        print(f"SHA-256 mismatch: {digest} != {args.sha256}", file=sys.stderr)
        print(f"assembled file kept for diagnosis at {assembled}", file=sys.stderr)
        return 4
    assembled.replace(output)
    shutil.rmtree(staging, ignore_errors=True)
    if args.part and args.part.exists():
        args.part.unlink()
    print(f"verified {output} sha256={digest} size={size} elapsed={time.monotonic() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
