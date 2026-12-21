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


def _profile_locked(profile: Path) -> bool:
    """Return True while Edge/Chrome holds the dedicated profile's lockfile."""
    lockfile = profile / "lockfile"
    if not lockfile.exists():
        return False
    try:
        with open(lockfile, "r+b"):
            return False
    except PermissionError:
        return True
    except OSError:
        return False


def _wait_for_browser_exit(
    proc: subprocess.Popen,
    profile: Path,
    startup_grace: float = 15.0,
) -> None:
    """Wait until the CineVault browser window really closes.

    Edge/Chrome can exit the launcher process immediately when it relaunches
    itself (e.g. --edge-skip-compat-layer-relaunch) or hands off --app= to an
    existing instance using the same --user-data-dir. Watching the profile
    lockfile keeps the local server alive for the real window instead of
    killing it mid-load (which causes ERR_CONNECTION_REFUSED).
    """
    saw_active = _profile_locked(profile)
    deadline = time.time() + startup_grace
    while True:
        proc_alive = proc.poll() is None
        locked = _profile_locked(profile)
        if locked:
            saw_active = True
        if not proc_alive and not locked:
            if saw_active or time.time() >= deadline:
                return
        time.sleep(0.5)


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
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CineVault.Desktop.App")
        except Exception:
            pass

    if _is_cinevault(PREFERRED_PORT):  # already running: just bring up another window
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
    browser = _find_browser()
    try:
        if browser:
            profile = DATA_DIR / "shell"
            profile.mkdir(parents=True, exist_ok=True)
            args = [
                browser,
                f"--app={url}",
                f"--user-data-dir={profile}",
                "--window-size=1440,900",
                "--no-first-run",
                "--no-default-browser-check",
                "--new-window",
                "--disable-background-mode",
            ]
            if Path(browser).name.lower() == "msedge.exe":
                args.append("--edge-skip-compat-layer-relaunch")
            proc = subprocess.Popen(args)
            if server is not None:
                _wait_for_browser_exit(proc, profile)
        else:
            webbrowser.open(url)
            while True:
                time.sleep(3600)
    except Exception as exc:
        _log_error(f"Launcher error: {exc}")
        raise
    finally:
        if server is not None:
            server.should_exit = True


if __name__ == "__main__":
    main()
