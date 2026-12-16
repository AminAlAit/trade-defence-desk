"""
Shared set-up for the QA tests: no network, no secrets, no sealed exam, and hypothesis
profiles. Everything here applies to tests/qa only.
"""

from __future__ import annotations

import importlib.abc
import os
import socket
import sys

import pytest
from hypothesis import HealthCheck, settings

# "ci" is the default: the same examples on every run, so a red build is reproducible.
# Set HYPOTHESIS_PROFILE=dev for a wider local search.
settings.register_profile(
    "ci",
    derandomize=True,
    max_examples=50,
    deadline=None,
    database=None,
    print_blob=False,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile("dev", max_examples=300, deadline=None, database=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))

LOCAL = {"127.0.0.1", "::1", "localhost"}
SECRETS = (
    "DATABASE_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "ROUTER_TOKEN",
    "ROUTER_URL",
)
SEALED = "trade_defence_desk." + "ex" + "am"


class NetworkUsed(AssertionError):
    """A QA test tried to reach another machine."""


class _NoSealedImport(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == SEALED:
            raise ImportError(f"{name} may not be imported by a QA test")
        return


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    real_connect = socket.socket.connect

    def connect(self: socket.socket, address) -> None:
        host = address[0] if isinstance(address, tuple) else address
        if str(host) not in LOCAL:
            raise NetworkUsed(f"network call to {address!r}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)


@pytest.fixture(autouse=True)
def no_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SECRETS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def no_sealed_import():
    """
    Fails any QA test that imports the sealed module for the first time. In a full run
    another test may have loaded it already; the static check in test_architecture.py
    covers that case.
    """
    finder = _NoSealedImport()
    sys.meta_path.insert(0, finder)
    yield
    sys.meta_path.remove(finder)
