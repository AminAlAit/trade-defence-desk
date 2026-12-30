"""
Starts the app on this laptop for the sweep, with the settings a check asks for.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
KEYS = ("OMNIROUTE_URL", "OMNIROUTE_KEY", "ROUTER_URL", "ROUTER_TOKEN", "TS_AUTHKEY")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


class App:
    """
    The app as the cloud runs it: streamlit_app.py. Without `keep_keys` it knows no AI model.
    """

    def __init__(
        self,
        keep_keys: bool = True,
        script: Path = ROOT / "streamlit_app.py",
        port: int = 0,
        **settings,
    ):
        env = dict(os.environ)
        if not keep_keys:  # empty, not missing: a missing one would be taken from .env
            env |= dict.fromkeys(KEYS, "")
        self.port = port = port or free_port()
        self.url = f"http://localhost:{port}"
        command = [sys.executable, "-m", "streamlit", "run", str(script)]
        command += ["--server.address", "localhost", "--server.port", str(port)]
        command += ["--server.headless", "true", "--server.fileWatcherType", "none"]
        self.process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=env | settings,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self._wait()

    def _wait(self) -> None:
        for _ in range(120):
            try:
                if httpx.get(f"{self.url}/_stcore/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(0.5)
        self.stop()
        raise SystemExit("The app did not start.")

    def stop(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()


class SlowModel:
    """
    A pretend AI model on this laptop: it takes the question and is silent for a while.
    """

    def __init__(self, seconds: float):
        class Answer(BaseHTTPRequestHandler):
            def do_POST(self):
                time.sleep(seconds)
                self.send_error(400)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("localhost", 0), Answer)
        self.server.daemon_threads = True
        self.url = f"http://localhost:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
