"""Entry point: ``python -m nexora_eval`` (run from the backend directory)."""
from __future__ import annotations

import argparse
import threading
import time
import webbrowser

import uvicorn

from .config import get_settings


def main() -> None:
    s = get_settings()
    ap = argparse.ArgumentParser(description="Nexora Eval Lab")
    ap.add_argument("--port", type=int, default=s.port)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    host = s.host if s.allow_lan else "127.0.0.1"
    url = f"http://127.0.0.1:{args.port}"
    if not args.no_browser:
        threading.Thread(target=lambda: (time.sleep(2), webbrowser.open(url)), daemon=True).start()
    print(f"Nexora Eval Lab running at {url}  (Ctrl+C to stop)")
    from .main import create_app

    uvicorn.run(create_app(), host=host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
