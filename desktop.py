"""CineVault desktop launcher: runs the local server inside a native Windows app window.

Uses pywebview (Windows WebView2 runtime) owned directly by CineVault.exe, so the
window, taskbar button, right-click menu, and icon all belong to CineVault — not Edge.
"""
import ctypes
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

import uvicorn
import webview

from database import DATA_DIR
from server import WEB_DIR, app

PREFERRED_PORT = 8508
ICON_PATH = WEB_DIR / "favicon.ico"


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


def _wait_ready(port: int, timeout: float = 20.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if _is_cinevault(port):
            return True
        time.sleep(0.15)
    return False


def _log_error(message: str) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(DATA_DIR / "cinevault.log", "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
    except OSError:
        pass


def main() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CineVault.Desktop.App")
        except Exception:
            pass

    if _is_cinevault(PREFERRED_PORT):  # already running: reuse local server
        port, server = PREFERRED_PORT, None
    else:
        port = _free_port()
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None)
        server = uvicorn.Server(config)
        threading.Thread(target=server.run, daemon=True).start()
        if not _wait_ready(port):
            _log_error(f"Local server failed to start on port {port}.")
            sys.exit("CineVault could not start its local server.")

    url = f"http://127.0.0.1:{port}"
    storage = DATA_DIR / "webview"
    storage.mkdir(parents=True, exist_ok=True)
    icon_arg = str(ICON_PATH) if ICON_PATH.is_file() else None

    try:
        webview.create_window(
            "CineVault",
            url=url,
            width=1440,
            height=900,
            min_size=(900, 600),
            background_color="#0b0b0f",
            text_select=True,
        )
        webview.start(
            gui="edgechromium" if sys.platform == "win32" else None,
            private_mode=False,
            storage_path=str(storage),
            icon=icon_arg,
        )
    except Exception as exc:
        _log_error(f"Launcher error: {exc}")
        raise
    finally:
        if server is not None:
            server.should_exit = True


if __name__ == "__main__":
    main()
