"""Local web server for Movie Rating Local.

Run:  python server.py   (opens http://127.0.0.1:8508)
"""
import os
import sys
import threading
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn
from dotenv import load_dotenv
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from actions import open_folder_in_explorer, pick_folder
from database import (
    get_movie,
    get_movies,
    get_settings,
    init_db,
    prune_missing_in_folder,
    set_settings,
    update_movie,
    upsert_movie,
)
from urllib.parse import urlparse
from library import build_items, library_stats
from metadata import _get_api_keys, match_all, missing_metadata_rows_on_disk
from moods import mood_catalog
from scanner import discover_video_files, normalize_path

load_dotenv()

_BUNDLE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
WEB_DIR = _BUNDLE / "web"
PORT = int(os.getenv("MOVIE_PORT", "8508"))

_scan_lock = threading.Lock()
_scan_state = {"running": False, "phase": "idle", "done": 0, "total": 0, "message": "", "error": None}


def _set_scan(**kwargs):
    with _scan_lock:
        _scan_state.update(kwargs)


def _active_rows() -> tuple[list[dict], str | None]:
    folder = get_settings().get("last_folder") or None
    rows = get_movies(folder_path=folder)
    if not rows and folder:
        rows, folder = get_movies(), None
    return rows, folder


def _json_error(message: str, status: int = 400):
    return JSONResponse({"error": message}, status_code=status)


# ---------------------------------------------------------------- scan worker

def _scan_worker(folder: str):
    try:
        _set_scan(running=True, phase="scanning", done=0, total=0, message="Looking for movie files…", error=None)
        norm = normalize_path(folder)
        candidates = discover_video_files(norm)
        total = len(candidates)
        if total == 0:
            _set_scan(running=False, phase="done", message="No movie files found (minimum 50 MB).")
            return
        _set_scan(total=total, message=f"Indexing {total} files…")
        found: set[str] = set()
        for i, c in enumerate(candidates, 1):
            found.add(c["file_path"])
            upsert_movie(
                c["file_path"], c["file_name"], c["file_size_bytes"], c["parsed_title"], c["parsed_year"],
                media_type=c["media_type"], series_key=c["series_key"], season=c["season"],
                episode=c["episode"], resolution=c["resolution"],
            )
            _set_scan(done=i)
        removed = prune_missing_in_folder(norm, found)
        set_settings("last_folder", norm)

        to_fetch = missing_metadata_rows_on_disk(get_movies(folder_path=norm))
        if to_fetch:
            _set_scan(phase="fetching", done=0, total=len(to_fetch), message="Fetching ratings, genres & synopses…")

            def on_progress(done, count, name):
                _set_scan(done=done, total=count, message=f"Fetching info… {name}")

            stats = match_all(to_fetch, on_progress=on_progress)
            if stats.get("stopped_reason"):
                msg = f"{stats['stopped_reason']} — matched {stats['matched']} before stopping"
                _set_scan(running=False, phase="error", error=stats["stopped_reason"], message=msg)
                return
            msg = f"Scanned {total} files · matched {stats['matched']} · unmatched {stats['unmatched']}"
            if stats.get("error"):
                msg += f" · errors {stats['error']}"
        else:
            msg = f"Found {total} titles — everything is up to date"
        if removed:
            msg += f" · removed {removed} deleted"
        _set_scan(running=False, phase="done", message=msg)
    except Exception as exc:  # surface to UI instead of dying silently
        _set_scan(running=False, phase="error", error=str(exc), message=f"Scan failed: {exc}")


# ---------------------------------------------------------------- endpoints

async def index(_request):
    return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-store"})


async def favicon(_request):
    return FileResponse(WEB_DIR / "favicon.ico", media_type="image/x-icon", headers={"Cache-Control": "no-store"})


async def api_library(_request):
    rows, folder = _active_rows()
    items = build_items(rows)
    return JSONResponse({
        "folder": folder or "",
        "items": items,
        "stats": library_stats(items),
        "moods": mood_catalog(),
        "missing": len(missing_metadata_rows_on_disk(rows)),
        "has_keys": bool(_get_api_keys().get("omdb")),
    })


async def api_state(request):
    body = await request.json()
    ids = [int(i) for i in body.get("ids", [])]
    data = {}
    if "watched" in body:
        data["watched"] = 1 if body["watched"] else 0
    if "favorite" in body:
        data["is_favorite"] = 1 if body["favorite"] else 0
    if not ids or not data:
        return _json_error("nothing to update")
    for movie_id in ids:
        update_movie(movie_id, data)
    return JSONResponse({"ok": True})

async def api_open(request):
    body = await request.json()
    movie = get_movie(int(body.get("id", 0)))
    if not movie:
        return _json_error("Movie not found", 404)
    error = await run_in_threadpool(open_folder_in_explorer, movie.get("file_path") or "")
    if error:
        return _json_error(error, 404)
    return JSONResponse({"ok": True})


ALLOWED_LINK_HOSTS = {"www.omdbapi.com", "omdbapi.com", "www.themoviedb.org", "themoviedb.org", "developer.themoviedb.org"}


async def api_open_url(request):
    """Open a help link in the user's default browser (works inside the desktop window too)."""
    body = await request.json()
    parsed = urlparse(body.get("url") or "")
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_LINK_HOSTS:
        return _json_error("Link not allowed")
    webbrowser.open(parsed.geturl())
    return JSONResponse({"ok": True})

async def api_browse(_request):
    picked = await run_in_threadpool(pick_folder)
    return JSONResponse({"folder": picked or ""})


async def api_scan_start(request):
    body = await request.json()
    folder = (body.get("folder") or "").strip()
    if not folder or not os.path.isdir(folder):
        return _json_error("That folder does not exist on this PC.")
    with _scan_lock:
        if _scan_state["running"]:
            return _json_error("A scan is already running.", 409)
        _scan_state.update(running=True, phase="scanning", done=0, total=0, message="Starting…", error=None)
    threading.Thread(target=_scan_worker, args=(folder,), daemon=True).start()
    return JSONResponse({"ok": True})


async def api_fetch_missing(_request):
    with _scan_lock:
        if _scan_state["running"]:
            return _json_error("A scan is already running.", 409)
        _scan_state.update(running=True, phase="fetching", done=0, total=0, message="Starting…", error=None)
    rows, _folder = _active_rows()
    to_fetch = missing_metadata_rows_on_disk(rows)

    def worker():
        try:
            if not to_fetch:
                _set_scan(running=False, phase="done", message="Everything is up to date")
                return

            def on_progress(done, count, name):
                _set_scan(done=done, total=count, message=f"Fetching info… {name}")

            stats = match_all(to_fetch, on_progress=on_progress)
            if stats.get("stopped_reason"):
                msg = f"{stats['stopped_reason']} — matched {stats['matched']} before stopping"
                _set_scan(running=False, phase="error", error=stats["stopped_reason"], message=msg)
                return
            _set_scan(running=False, phase="done", message=f"Updated {stats['matched']} titles")
        except Exception as exc:
            _set_scan(running=False, phase="error", error=str(exc), message=f"Failed: {exc}")

    threading.Thread(target=worker, daemon=True).start()
    return JSONResponse({"ok": True})


async def api_scan_status(_request):
    with _scan_lock:
        return JSONResponse(dict(_scan_state))


async def api_settings_get(_request):
    keys = _get_api_keys()
    return JSONResponse({
        "omdb_set": bool(keys.get("omdb")), "tmdb_set": bool(keys.get("tmdb")),
        # Served only on 127.0.0.1 so the user can see/copy the keys they saved.
        "omdb": keys.get("omdb") or "", "tmdb": keys.get("tmdb") or "",
    })


def _check_omdb_key(key: str) -> str | None:
    """Return an error message if OMDb rejects this key, else None."""
    try:
        r = httpx.get("https://www.omdbapi.com/", params={"apikey": key, "i": "tt0111161"}, timeout=15.0)
    except httpx.HTTPError:
        return None  # offline: accept the key and let the first scan report any problem
    if r.status_code == 401 or (r.headers.get("content-type", "").startswith("application/json") and r.json().get("Response") == "False" and "key" in (r.json().get("Error") or "").lower()):
        return "OMDb rejected this key. Check it and make sure you activated it from the email."
    return None


async def api_settings_post(request):
    body = await request.json()
    omdb = (body.get("omdb") or "").strip() if isinstance(body.get("omdb"), str) else ""
    tmdb = (body.get("tmdb") or "").strip() if isinstance(body.get("tmdb"), str) else ""
    if omdb:
        error = await run_in_threadpool(_check_omdb_key, omdb)
        if error:
            return _json_error(error)
        set_settings("omdb", omdb)
    if tmdb:
        set_settings("tmdb", tmdb)
    return JSONResponse({"ok": True})

routes = [
    Route("/", index),
    Route("/favicon.ico", favicon),
    Route("/api/library", api_library),
    Route("/api/state", api_state, methods=["POST"]),
    Route("/api/open", api_open, methods=["POST"]),
    Route("/api/open-url", api_open_url, methods=["POST"]),
    Route("/api/browse", api_browse, methods=["POST"]),
    Route("/api/scan", api_scan_start, methods=["POST"]),
    Route("/api/scan/status", api_scan_status),
    Route("/api/fetch-missing", api_fetch_missing, methods=["POST"]),
    Route("/api/settings", api_settings_get),
    Route("/api/settings", api_settings_post, methods=["POST"]),
    Mount("/static", StaticFiles(directory=WEB_DIR), name="static"),
]

@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = Starlette(routes=routes, lifespan=lifespan)


if __name__ == "__main__":
    if os.getenv("MOVIE_NO_BROWSER") != "1":
        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
