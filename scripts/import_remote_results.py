"""Import one remote model result file into a locally prepared Nexora remote run.

Usage (from the repository root, Windows):
    backend\\.venv\\Scripts\\python.exe scripts\\import_remote_results.py ^
        --experiment-id exp_... --file results_qwen3.jsonl

The app must already be running on the local machine. Only loopback addresses are accepted;
this script never opens a network listener and never prints the result content.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


def loopback(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--experiment-id", required=True, help="Remote run id returned by /api/remote/runs")
    ap.add_argument("--file", required=True, help="Result JSONL downloaded from Kaggle")
    ap.add_argument("--workspace-id", default="", help="Workspace id (optional when unambiguous)")
    ap.add_argument("--base-url", default="http://127.0.0.1:8765")
    args = ap.parse_args(argv)
    base = args.base_url.rstrip("/")
    if not loopback(base):
        print("Refusing a non-loopback base URL. The application must stay local.", file=sys.stderr)
        return 2
    path = Path(args.file)
    if not path.is_file():
        print(f"File not found: {path}", file=sys.stderr)
        return 2
    text = path.read_text(encoding="utf-8")
    url = f"{base}/api/remote/runs/{args.experiment_id}/import"
    if args.workspace_id:
        url += f"?workspace_id={args.workspace_id}"
    body = json.dumps({"results_jsonl": text}).encode("utf-8")
    req = Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", "X-Eval-Client": "1"})
    try:
        with urlopen(req, timeout=300) as resp:  # noqa: S310 - loopback URL enforced above
            payload = json.loads(resp.read().decode("utf-8"))
    except HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail).get("detail", detail)
        except json.JSONDecodeError:
            pass
        print(f"Import refused (HTTP {e.code}): {detail}", file=sys.stderr)
        return 1
    except URLError as e:
        print(f"Could not reach the local app at {base}: {e.reason}", file=sys.stderr)
        return 2
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
