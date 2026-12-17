"""
The demo page for Streamlit Community Cloud, which runs this file from the repository root.
With a Tailscale key in the app's secrets, the stage page reaches the AI Router over Tailscale.
When the router cannot be reached, or with ?page=classic, it shows the older demo page.
On a laptop, use: uv run tdd demo
"""

import hashlib
import json
import os
import platform
import runpy
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
PAGES = ROOT / "src" / "trade_defence_desk"
sys.path.insert(0, str(ROOT / "src"))  # works whether or not the cloud installs the package

VERSION = "1.106.6"
BUILDS = {
    "x86_64": ("amd64", "c5913f5e0ffe507759df6bdc318c6668b808dd798dd48ccdb085403c3b702eb7"),
    "aarch64": ("arm64", "76acc25127c51ea02241030e996e986144d8b9e1097140bba84bd37853ed0c28"),
}
HOME = Path("/tmp/tdd-tailscale")
SOCK = HOME / "tailscaled.sock"
PROXY = "localhost:1055"
RETRY = 300  # seconds before a failed connection is tried again
SECRETS = ("ROUTER_URL", "ROUTER_TOKEN", "TS_AUTHKEY")


def copy_secrets() -> None:
    """
    The app's secrets into the environment, where the desk looks for them.
    """
    try:
        for name in SECRETS:
            if name in st.secrets:
                os.environ.setdefault(name, str(st.secrets[name]))
    except Exception:  # no secrets file on a laptop
        pass


def download(arch: str, sha256: str) -> Path:
    """
    The Tailscale programs, checked against the published checksum.
    """
    folder = HOME / f"tailscale_{VERSION}_{arch}"
    if (folder / "tailscaled").exists():
        return folder
    url = f"https://pkgs.tailscale.com/stable/tailscale_{VERSION}_{arch}.tgz"
    data = urllib.request.urlopen(url, timeout=60).read()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise RuntimeError("the Tailscale download did not match its checksum")
    HOME.mkdir(parents=True, exist_ok=True)
    archive = HOME / "tailscale.tgz"
    archive.write_bytes(data)
    with tarfile.open(archive) as tar:
        tar.extractall(HOME, filter="data")
    return folder


def tailscale(folder: Path, *args: str) -> subprocess.CompletedProcess:
    """
    One tailscale command against our own daemon.
    """
    command = [str(folder / "tailscale"), f"--socket={SOCK}", *args]
    return subprocess.run(command, capture_output=True, text=True, timeout=90)


@st.cache_resource(show_spinner=False)
def daemon(folder: str) -> subprocess.Popen:
    """
    The tailscaled process, started once per server.
    """
    SOCK.unlink(missing_ok=True)  # left over from a daemon that died
    log = open(HOME / "tailscaled.log", "ab")  # the daemon keeps writing to it
    proc = subprocess.Popen(
        [
            str(Path(folder) / "tailscaled"),
            "--tun=userspace-networking",
            "--state=mem:",
            f"--socket={SOCK}",
            f"--outbound-http-proxy-listen={PROXY}",
            "--no-logs-no-support",
        ],
        stdout=log,
        stderr=log,
    )
    log.close()  # the daemon has its own handle
    for _ in range(30):  # the daemon makes its socket when it is ready
        if SOCK.exists():
            break
        time.sleep(0.5)
    return proc


def state(folder: Path) -> str:
    """
    The daemon's state and health, without any address.
    """
    try:
        status = json.loads(tailscale(folder, "status", "--json").stdout)
        return f"{status.get('BackendState')}, {len(status.get('Health') or [])} health warnings"
    except Exception:
        return "unknown"


@st.cache_resource(show_spinner="Connecting to the AI Router...")
def join_tailnet() -> tuple[str, float]:
    """
    Join the tailnet once per server and send plain http calls through it.
    """
    key = os.environ.get("TS_AUTHKEY", "")
    build = BUILDS.get(platform.machine())
    if not key or sys.platform != "linux" or build is None:
        return "no Tailscale", time.time()
    keyfile = HOME / "authkey"
    try:
        folder = download(*build)
        if daemon(str(folder)).poll() is not None:
            daemon.clear()
            print("tailscaled exited:", state(folder))
            return "Tailscale did not start", time.time()
        with os.fdopen(os.open(keyfile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            f.write(key)  # readable by this user only, from the start
        up = tailscale(
            folder,
            "up",
            f"--auth-key=file:{keyfile}",
            "--hostname=trade-defence-desk",
            "--accept-dns=false",
            "--shields-up",
        )
        if up.returncode != 0:
            print("tailscale up failed:", state(folder))
            return "Tailscale did not connect", time.time()
    except Exception as e:  # never show the key or the address in a traceback
        print("tailscale did not start:", type(e).__name__)
        return "Tailscale did not start", time.time()
    finally:
        keyfile.unlink(missing_ok=True)
    # only plain http goes through the proxy; the acts come from europa.eu directly
    os.environ["HTTP_PROXY"] = os.environ["http_proxy"] = f"http://{PROXY}"
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "europa.eu,localhost,127.0.0.1"
    # download() left urllib an opener made before the proxy was set; this one uses it
    urllib.request.install_opener(urllib.request.build_opener())
    print("tailscale connected")
    return "connected", time.time()


@st.cache_data(ttl=60, show_spinner=False)
def router_ok() -> bool:
    """
    Does the AI Router answer? Checked at most once a minute.
    """
    from trade_defence_desk import demo

    try:
        demo.load_env()  # a laptop keeps the router in .env; the cloud in its secrets
        up = demo.router_up(timeout=5)
    except Exception as e:  # never show the address in a traceback
        print("router check failed:", type(e).__name__)
        up = False
    print("router", "up" if up else "NOT reachable")
    return up


copy_secrets()
result, when = join_tailnet()
if result not in ("connected", "no Tailscale") and time.time() - when > RETRY:
    join_tailnet.clear()  # try again on the next click
if st.query_params.get("page") != "classic" and router_ok():
    os.environ["TDD_PUBLIC"] = "1"  # the reads are shared, so no Start over
    runpy.run_path(str(PAGES / "stage_app.py"), run_name="__main__")
else:
    runpy.run_path(str(PAGES / "demo_app.py"), run_name="__main__")
