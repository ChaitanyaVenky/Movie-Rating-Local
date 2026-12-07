import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from database import (
    delete_setting,
    get_connection,
    get_movie,
    get_movies,
    get_settings,
    get_unmatched_movies,
    init_db,
    prune_missing_in_folder,
    set_settings,
    update_movie,
    upsert_movie,
)


def test_init_db_creates_movies_and_settings_tables():
    init_db()
    conn = get_connection()
    names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    conn.close()
    assert {"movies", "settings"} <= names


def test_upsert_and_get_movie():
    init_db()
    row = upsert_movie("/tmp/test_movie.2010.mkv", "test_movie.2010.mkv", 600000000, "Test Movie", 2010)
    fetched = get_movie(row["id"])
    assert fetched is not None
    assert fetched["file_path"] == os.path.normpath("/tmp/test_movie.2010.mkv")
    assert fetched["status"] == "unmatched"


def test_update_movie_status_and_fields():
    init_db()
    row = upsert_movie("/tmp/test_movie2.2011.mkv", "test_movie2.2011.mkv", 700000000, "Test Movie 2", 2011)
    ok = update_movie(row["id"], {"status": "matched", "imdb_rating": 8.8})
    assert ok is True
    assert get_movie(row["id"])["status"] == "matched"
    assert get_movie(row["id"])["imdb_rating"] == 8.8


def test_deduplicates_mixed_slash_paths_on_init():
    init_db()
    conn = get_connection()
    conn.execute("DELETE FROM movies WHERE file_name = 'slash_dup.mkv'")
    conn.execute(
        "INSERT INTO movies (file_path, file_name, file_size_bytes, status, created_at) "
        "VALUES ('E:/TestDedup\\\\slash_dup.mkv', 'slash_dup.mkv', 100, 'error', '2026-01-01')"
    )
    conn.execute(
        "INSERT INTO movies (file_path, file_name, file_size_bytes, status, imdb_rating, created_at) "
        "VALUES ('E:\\\\TestDedup\\\\slash_dup.mkv', 'slash_dup.mkv', 100, 'matched', 8.5, '2026-01-01')"
    )
    conn.commit()
    conn.close()

    init_db()
    rows = [m for m in get_movies() if m["file_name"] == "slash_dup.mkv"]
    assert len(rows) == 1
    assert rows[0]["status"] == "matched"
    assert rows[0]["imdb_rating"] == 8.5


def test_prune_missing_in_folder_removes_deleted_movies():
    init_db()
    folder = r"D:\PruneTestFolder"
    keep_path = os.path.join(folder, "Keep.2020.mkv")
    gone_path = os.path.join(folder, "Gone.2020.mkv")
    upsert_movie(keep_path, "Keep.2020.mkv", 100, "Keep", 2020)
    upsert_movie(gone_path, "Gone.2020.mkv", 100, "Gone", 2020)

    removed = prune_missing_in_folder(folder, {keep_path})
    assert removed >= 1
    remaining = {m["file_name"] for m in get_movies(folder_path=folder)}
    assert "Keep.2020.mkv" in remaining
    assert "Gone.2020.mkv" not in remaining


def test_settings_roundtrip_and_delete():
    init_db()
    set_settings("omdb", "test-key")
    assert get_settings().get("omdb") == "test-key"
    delete_setting("omdb")
    assert "omdb" not in get_settings()


def test_get_unmatched_movies_returns_only_unmatched():
    init_db()
    matched_row = upsert_movie("/tmp/test_movie3.2012.mkv", "test_movie3.2012.mkv", 100, "Matched Movie", 2012)
    update_movie(matched_row["id"], {"status": "matched"})
    upsert_movie("/tmp/test_movie4.2013.mkv", "test_movie4.2013.mkv", 200, "Unmatched Movie", 2013)

    unmatched = get_unmatched_movies()
    paths = [m["file_path"] for m in unmatched]
    assert os.path.normpath("/tmp/test_movie4.2013.mkv") in paths
    assert os.path.normpath("/tmp/test_movie3.2012.mkv") not in paths
