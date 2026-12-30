"""
Starts the app on this laptop for the sweep, with the settings a check asks for.
"""

from __future__ import annotations

import json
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
        self.seconds = seconds
        self.asked = 0
        model = self

        class Answer(BaseHTTPRequestHandler):
            def do_POST(self):
                model.asked += 1
                self.rfile.read(int(self.headers["content-length"]))
                model.answer(self)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("localhost", 0), Answer)
        self.server.daemon_threads = True
        self.url = f"http://localhost:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, to: BaseHTTPRequestHandler) -> None:
        time.sleep(self.seconds)
        to.send_error(400)

    def stop(self) -> None:
        self.server.shutdown()


class WritingModel(SlowModel):
    """
    A pretend AI model that writes the given answer piece by piece. Its first answer is from
    "pretend-1", its second one from "pretend-2".
    """

    def __init__(self, seconds: float, reading: dict):
        super().__init__(seconds)
        self.text = json.dumps(reading)

    def answer(self, to: BaseHTTPRequestHandler) -> None:
        model, size = f"x/pretend-{self.asked}:free", len(self.text) // 20 + 1
        parts = [{"content": self.text[i : i + size]} for i in range(0, len(self.text), size)]
        to.send_response(200)
        to.send_header("content-type", "text/event-stream")
        to.end_headers()
        for part in [*parts, {}]:
            choice = {"index": 0, "delta": part, "finish_reason": None if part else "stop"}
            chunk = {"id": "1", "object": "chat.completion.chunk", "created": 1, "model": model}
            try:
                to.wfile.write(f"data: {json.dumps(chunk | {'choices': [choice]})}\n\n".encode())
                to.wfile.flush()
            except OSError:
                return  # the app went away
            time.sleep(self.seconds / 20)
        to.wfile.write(b"data: [DONE]\n\n")
