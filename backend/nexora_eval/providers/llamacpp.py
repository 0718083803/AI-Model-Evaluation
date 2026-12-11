"""Managed llama.cpp ``llama-server`` process.

We never execute anything that came with a downloaded model: the only binary we run is the
llama-server executable the user configured in Settings, with an explicit argument list
(no shell), bound to 127.0.0.1 on a free port.
"""
from __future__ import annotations

import logging
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import psutil

from ..config import GenerationDefaults
from .base import ChatProvider, GenerationResult, Message, ProviderError
from .openai_compat import OpenAICompatProvider

log = logging.getLogger(__name__)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class RssSampler:
    """Samples resident memory of a process tree to capture peak usage."""

    def __init__(self, pid: int, interval: float = 0.1) -> None:
        self.pid = pid
        self.interval = interval
        self.peak_mb = 0.0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _rss(self) -> float:
        try:
            p = psutil.Process(self.pid)
            total = p.memory_info().rss
            for c in p.children(recursive=True):
                try:
                    total += c.memory_info().rss
                except psutil.Error:
                    pass
            return total / 1024 / 1024
        except psutil.Error:
            return 0.0

    def _run(self) -> None:
        while not self._stop.is_set():
            self.peak_mb = max(self.peak_mb, self._rss())
            self._stop.wait(self.interval)

    def __enter__(self) -> "RssSampler":
        self.peak_mb = self._rss()
        self._t.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._stop.set()
        self._t.join(1)
        self.peak_mb = max(self.peak_mb, self._rss())


class LlamaServerProcess:
    def __init__(self, binary: str, model_path: str, params: GenerationDefaults, log_path: Path) -> None:
        self.binary = binary
        self.model_path = model_path
        self.params = params
        self.log_path = log_path
        self.port = _free_port()
        self.proc: subprocess.Popen | None = None
        self.load_time_ms: float | None = None
        self.idle_rss_mb: float | None = None
        self.cpu_percent_samples: list[float] = []
        self.exit_code: int | None = None  # set when the process has exited (crash or stop)

    def log_tail(self, n: int = 15) -> str:
        try:
            lines = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            return "\n".join(lines[-n:])
        except OSError:
            return ""

    def poll_exit(self) -> int | None:
        if self.proc is not None and self.proc.poll() is not None:
            self.exit_code = self.proc.returncode
        return self.exit_code

    def args(self) -> list[str]:
        p = self.params
        a = [self.binary, "-m", self.model_path, "--host", "127.0.0.1", "--port", str(self.port), "-c", str(p.n_ctx)]
        if p.threads:
            a += ["-t", str(p.threads)]
        if p.batch_size:
            a += ["-b", str(p.batch_size)]
        a += ["-ngl", str(p.n_gpu_layers), "-np", "1"]  # one slot: KV cache sized for a single request
        return a

    def start(self, timeout_s: float = 300.0) -> float:
        if not Path(self.binary).is_file():
            raise ProviderError(f"llama-server binary not found at configured path: {self.binary}")
        if not Path(self.model_path).is_file():
            raise ProviderError(f"Model file not found: {self.model_path}")
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        logf = open(self.log_path, "ab")
        t0 = time.perf_counter()
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        self.proc = subprocess.Popen(self.args(), stdout=logf, stderr=subprocess.STDOUT, shell=False, creationflags=flags)
        url = f"http://127.0.0.1:{self.port}/health"
        while time.perf_counter() - t0 < timeout_s:
            if self.proc.poll() is not None:
                self.exit_code = self.proc.returncode
                raise ProviderError(f"llama-server exited during load (exit code {self.proc.returncode}). "
                                    f"Last log lines:\n{self.log_tail()}")
            try:
                r = httpx.get(url, timeout=2)
                if r.status_code == 200 and r.json().get("status") in ("ok", None):
                    self.load_time_ms = (time.perf_counter() - t0) * 1000
                    try:
                        self.idle_rss_mb = psutil.Process(self.proc.pid).memory_info().rss / 1024 / 1024
                    except psutil.Error:
                        pass
                    return self.load_time_ms
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(0.25)
        self.stop()
        raise ProviderError(f"llama-server did not become ready within {timeout_s}s")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(5)
        if self.proc is not None:
            self.exit_code = self.proc.returncode
        self.proc = None

    @property
    def alive(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)


class LlamaCppProvider(ChatProvider):
    """Chat provider bound to a running LlamaServerProcess; measures peak RSS per request."""

    kind = "llamacpp_server"
    is_external = False
    capabilities = {"streaming": True, "cancellation": True, "json_mode": True, "token_counts": True, "seed": True}

    def __init__(self, label: str, server: LlamaServerProcess) -> None:
        super().__init__(label)
        self.server = server
        self._client = OpenAICompatProvider(
            label, f"http://127.0.0.1:{server.port}/v1", "local", is_external=False, send_llamacpp_extras=True, max_retries=0
        )

    def chat(self, messages: list[Message], params: GenerationDefaults, timeout_s: float = 300.0, *,
             cancel: threading.Event | None = None, json_mode: bool = False) -> GenerationResult:
        if not self.server.alive:
            code = self.server.poll_exit()
            raise ProviderError(f"llama-server process is not running (exit code {code}). Last log lines:\n{self.server.log_tail()}")
        assert self.server.proc is not None
        try:
            with RssSampler(self.server.proc.pid) as s:
                res = self._client.chat(messages, params, timeout_s, cancel=cancel, json_mode=json_mode)
        except ProviderError as e:
            code = self.server.poll_exit()
            if code is not None:
                raise ProviderError(f"llama-server exited during generation (exit code {code}): {e}") from e
            raise
        res.peak_rss_mb = s.peak_mb
        res.raw.setdefault("runtime", "llama.cpp llama-server")
        return res


class LoadedModelRegistry:
    """At most one llama-server is kept loaded for interactive testing to protect RAM."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.current: dict[str, Any] | None = None  # {model_id, server}

    def load(self, model_id: str, binary: str, model_path: str, params: GenerationDefaults, log_path: Path) -> tuple[LlamaServerProcess, bool]:
        """Returns (server, freshly_loaded). Reloads if runtime params (ctx, threads, gpu, batch) differ."""
        key = (params.n_ctx, params.threads, params.n_gpu_layers, params.batch_size)
        with self._lock:
            if self.current and self.current["model_id"] == model_id and self.current["server"].alive and self.current.get("key") == key:
                return self.current["server"], False
            self._unload_locked()
            srv = LlamaServerProcess(binary, model_path, params, log_path)
            srv.start()
            self.current = {"model_id": model_id, "server": srv, "key": key}
            return srv, True

    def is_loaded(self, model_id: str, params: GenerationDefaults) -> bool:
        key = (params.n_ctx, params.threads, params.n_gpu_layers, params.batch_size)
        c = self.current
        return bool(c and c["model_id"] == model_id and c["server"].alive and c.get("key") == key)

    def unload(self) -> None:
        with self._lock:
            self._unload_locked()

    def _unload_locked(self) -> None:
        if self.current:
            self.current["server"].stop()
            self.current = None

    def status(self) -> dict[str, Any] | None:
        if not self.current:
            return None
        srv: LlamaServerProcess = self.current["server"]
        rss = None
        if srv.proc is not None:
            try:
                rss = psutil.Process(srv.proc.pid).memory_info().rss / 1048576
            except psutil.Error:
                pass
        return {"model_id": self.current["model_id"], "alive": srv.alive, "port": srv.port, "load_time_ms": srv.load_time_ms,
                "pid": srv.proc.pid if srv.proc else None, "rss_mb": rss, "exit_code": srv.poll_exit()}

    def owned_pid(self) -> int | None:
        if self.current and self.current["server"].proc is not None:
            return self.current["server"].proc.pid
        return None


loaded_models = LoadedModelRegistry()
