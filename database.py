import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import sys

BASE_DIR = Path(__file__).resolve().parent
if getattr(sys, "frozen", False):
    # Installed app: keep user data in %APPDATA%, never inside Program Files.
    DATA_DIR = Path(os.getenv("APPDATA", Path.home())) / "CineVault"
else:
    DATA_DIR = BASE_DIR / "data"
DB_PATH = Path(os.getenv("MOVIE_DB_PATH", DATA_DIR / "movies.db"))
POSTER_DIR = DATA_DIR / "posters"

# Columns added after the first release; init_db() ALTERs older DBs to match.
NEW_COLUMNS = {
    "media_type": "TEXT NOT NULL DEFAULT 'movie'",
    "series_key": "TEXT",
    "season": "INTEGER",
    "episode": "INTEGER",
    "resolution": "TEXT",
    "is_favorite": "INTEGER NOT NULL DEFAULT 0",
    "watched": "INTEGER NOT NULL DEFAULT 0",
    "my_rating": "INTEGER",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS movies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT UNIQUE NOT NULL,
    file_name TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    parsed_title TEXT,
    parsed_year INTEGER,
    imdb_id TEXT,
    title TEXT,
    year INTEGER,
    imdb_rating REAL,
    imdb_votes INTEGER,
    genres TEXT,
    plot TEXT,
    director TEXT,
    actors TEXT,
    runtime INTEGER,
    poster_local_path TEXT,
    status TEXT NOT NULL DEFAULT 'unmatched',
    error_message TEXT,
    created_at TEXT NOT NULL,
    media_type TEXT NOT NULL DEFAULT 'movie',
    series_key TEXT,
    season INTEGER,
    episode INTEGER,
    resolution TEXT,
    is_favorite INTEGER NOT NULL DEFAULT 0,
    watched INTEGER NOT NULL DEFAULT 0,
    my_rating INTEGER
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

MOVIE_COLUMNS = [
    "file_path", "file_name", "file_size_bytes", "parsed_title", "parsed_year",
    "imdb_id", "title", "year", "imdb_rating", "imdb_votes", "genres", "plot",
    "director", "actors", "runtime", "poster_local_path", "status", "error_message",
] + list(NEW_COLUMNS.keys())


def _norm_path(path: str) -> str:
    return os.path.normpath(path) if path else ""


def _path_key(path: str) -> str:
    return os.path.normcase(_norm_path(path))


def get_connection():
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _deduplicate_paths(conn: sqlite3.Connection) -> None:
    """Merge duplicate rows caused by mixed slash separators (e.g. E:/ vs E:\\)."""
    rows = conn.execute(
        "SELECT id, file_path, status, poster_local_path, imdb_rating FROM movies ORDER BY id ASC"
    ).fetchall()
    groups: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        groups.setdefault(_path_key(row["file_path"]), []).append(row)

    def _rank(r: sqlite3.Row) -> tuple:
        return (
            1 if r["poster_local_path"] else 0,
            1 if r["status"] == "matched" else 0,
            1 if r["imdb_rating"] is not None else 0,
            -r["id"],
        )

    for dup_rows in groups.values():
        best = max(dup_rows, key=_rank)
        canonical = _norm_path(best["file_path"])
        for other in dup_rows:
            if other["id"] != best["id"]:
                conn.execute("DELETE FROM movies WHERE id = ?", (other["id"],))
        if best["file_path"] != canonical:
            conn.execute("UPDATE movies SET file_path = ? WHERE id = ?", (canonical, best["id"]))


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    POSTER_DIR.mkdir(parents=True, exist_ok=True)
    conn = get_connection()
    conn.executescript(SCHEMA)
    existing = {row[1] for row in conn.execute("PRAGMA table_info(movies)")}
    for column, declaration in NEW_COLUMNS.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE movies ADD COLUMN {column} {declaration}")
    for column in (
        "imdb_id", "title", "year", "imdb_rating", "imdb_votes", "genres",
        "plot", "director", "actors", "runtime", "poster_local_path", "error_message",
    ):
        conn.execute(f"UPDATE movies SET {column} = NULL WHERE CAST({column} AS TEXT) = 'N/A'")
    _deduplicate_paths(conn)
    conn.commit()
    conn.close()


def row_to_movie(row) -> dict:
    return {key: row[key] for key in row.keys()}


def upsert_movie(
    file_path: str,
    file_name: str,
    file_size_bytes: int,
    parsed_title,
    parsed_year,
    media_type: str = "movie",
    series_key=None,
    season=None,
    episode=None,
    resolution=None,
) -> dict:
    norm = _norm_path(file_path)
    conn = get_connection()
    existing = conn.execute("SELECT id FROM movies WHERE file_path = ?", (norm,)).fetchone()
    parsed = (media_type, series_key, season, episode, resolution, parsed_title, parsed_year, file_name, file_size_bytes)
    if existing is not None:
        # Update in place so matched metadata survives a rescan.
        conn.execute(
            "UPDATE movies SET media_type = ?, series_key = ?, season = ?, episode = ?, resolution = ?, "
            "parsed_title = ?, parsed_year = ?, file_name = ?, file_size_bytes = ? WHERE id = ?",
            (*parsed, existing["id"]),
        )
        row_id = existing["id"]
    else:
        cursor = conn.execute(
            "INSERT INTO movies (file_path, file_name, file_size_bytes, parsed_title, parsed_year, "
            "media_type, series_key, season, episode, resolution, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unmatched', ?)",
            (
                norm, file_name, file_size_bytes, parsed_title, parsed_year,
                media_type, series_key, season, episode, resolution,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        row_id = cursor.lastrowid
    conn.commit()
    row = conn.execute("SELECT * FROM movies WHERE id = ?", (row_id,)).fetchone()
    conn.close()
    return row_to_movie(row)


def _is_under_folder(file_path: str, folder_path: str) -> bool:
    if not file_path or not folder_path:
        return False
    f_norm = _path_key(file_path)
    d_norm = _path_key(folder_path).rstrip("\\/")
    return f_norm == d_norm or f_norm.startswith(d_norm + os.sep)


def prune_missing_in_folder(folder_path: str, current_paths: set[str]) -> int:
    """Delete DB rows under folder_path whose files no longer exist on disk."""
    keep = {_path_key(p) for p in current_paths}
    conn = get_connection()
    rows = conn.execute("SELECT id, file_path FROM movies").fetchall()
    to_delete = [
        row["id"]
        for row in rows
        if _is_under_folder(row["file_path"], folder_path) and _path_key(row["file_path"]) not in keep
    ]
    if to_delete:
        placeholders = ",".join("?" for _ in to_delete)
        conn.execute(f"DELETE FROM movies WHERE id IN ({placeholders})", to_delete)
        conn.commit()
    conn.close()
    return len(to_delete)


def get_movies(folder_path: str | None = None) -> list:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM movies ORDER BY created_at DESC").fetchall()
    conn.close()
    movies = [row_to_movie(r) for r in rows]
    if folder_path:
        movies = [m for m in movies if _is_under_folder(m.get("file_path") or "", folder_path)]
    return movies


def get_unmatched_movies() -> list:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM movies WHERE status IN ('unmatched', 'error') ORDER BY created_at DESC").fetchall()
    conn.close()
    return [row_to_movie(r) for r in rows]


def get_movie(movie_id: int) -> dict | None:
    conn = get_connection()
    row = conn.execute("SELECT * FROM movies WHERE id = ?", (movie_id,)).fetchone()
    conn.close()
    return row_to_movie(row) if row is not None else None


def update_movie(movie_id: int, data: dict) -> bool:
    if not data:
        return False
    assignments = []
    params = []
    for key, value in data.items():
        if key not in MOVIE_COLUMNS:
            continue
        assignments.append(f"{key} = ?")
        params.append(value)
    if not assignments:
        return False
    conn = get_connection()
    cursor = conn.execute(f"UPDATE movies SET {', '.join(assignments)} WHERE id = ?", (*params, movie_id))
    conn.commit()
    ok = cursor.rowcount > 0
    conn.close()
    return ok


def get_settings() -> dict:
    conn = get_connection()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    conn.close()
    return {row["key"]: row["value"] for row in rows}


def set_settings(key: str, value: str):
    conn = get_connection()
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()
    conn.close()


def delete_setting(key: str):
    conn = get_connection()
    conn.execute("DELETE FROM settings WHERE key = ?", (key,))
    conn.commit()
    conn.close()
