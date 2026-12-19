"""CineVault desktop launcher: runs the local server and shows it in a native app window.

The window is Microsoft Edge (preinstalled on Windows 10/11) in --app mode, so there is no
address bar or tabs — it behaves like any other installed desktop application. Closing the
window shuts the server down.
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from database import DATA_DIR
from server import app

PREFERRED_PORT = 8508


def _free_port() -> int:
    for port in (PREFERRED_PORT, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("No free port available")


def _is_cinevault(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/settings", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def _find_browser() -> str | None:
    candidates = []
    for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            candidates += [
                Path(base) / "Microsoft/Edge/Application/msedge.exe",
                Path(base) / "Google/Chrome/Application/chrome.exe",
            ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return shutil.which("msedge") or shutil.which("chrome")


def _wait_ready(port: int, timeout: float = 20.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if _is_cinevault(port):
            return True
        time.sleep(0.15)
    return False


def main() -> None:
    if _is_cinevault(PREFERRED_PORT):  # already running: just bring up another window
        port, server = PREFERRED_PORT, None
    else:
        port = _free_port()
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None)
        server = uvicorn.Server(config)
        threading.Thread(target=server.run, daemon=True).start()
        if not _wait_ready(port):
            sys.exit("CineVault could not start its local server.")

    url = f"http://127.0.0.1:{port}"
    browser = _find_browser()
    try:
        if browser:
            profile = DATA_DIR / "shell"
            profile.mkdir(parents=True, exist_ok=True)
            proc = subprocess.Popen([
                browser, f"--app={url}", f"--user-data-dir={profile}",
                "--window-size=1440,900", "--no-first-run", "--no-default-browser-check",
            ])
            proc.wait()  # returns when the app window is closed
        else:
            webbrowser.open(url)
            while True:
                time.sleep(3600)
    finally:
        if server is not None:
            server.should_exit = True


if __name__ == "__main__":
    main()
