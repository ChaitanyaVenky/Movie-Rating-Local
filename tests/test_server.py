import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from starlette.testclient import TestClient

from database import delete_setting, init_db, set_settings, update_movie, upsert_movie
from server import app


def _seed():
    init_db()
    delete_setting("last_folder")
    m1 = upsert_movie(r"D:\TestWeb\Inception.2010.mkv", "Inception.2010.mkv", 1000, "Inception", 2010)
    update_movie(m1["id"], {"status": "matched", "title": "Inception", "year": 2010, "imdb_rating": 8.8,
                            "genres": "Action, Sci-Fi", "plot": "A thief enters dreams.", "runtime": 148})
    m2 = upsert_movie(r"D:\TestWeb\Superbad.2007.mkv", "Superbad.2007.mkv", 1000, "Superbad", 2007)
    update_movie(m2["id"], {"status": "matched", "title": "Superbad", "year": 2007, "imdb_rating": 7.6,
                            "genres": "Comedy", "plot": "Hilarious party night with friends."})
    set_settings("last_folder", r"D:\TestWeb")
    return m1["id"], m2["id"]


def test_index_and_static_assets_served():
    with TestClient(app) as c:
        assert "CineVault" in c.get("/").text
        assert c.get("/static/app.js").status_code == 200
        assert c.get("/static/style.css").status_code == 200


def test_library_returns_items_with_moods_and_stats():
    _seed()
    with TestClient(app) as c:
        data = c.get("/api/library").json()
    titles = {i["title"]: i for i in data["items"]}
    assert titles["Inception"]["mood"] == "mind"
    assert titles["Superbad"]["mood"] == "feelgood"
    assert data["stats"]["total"] == 2
    assert any(m["key"] == "other" for m in data["moods"])


def test_state_endpoint_persists_watched_and_favorite():
    m1, _ = _seed()
    with TestClient(app) as c:
        assert c.post("/api/state", json={"ids": [m1], "watched": True, "favorite": True}).json()["ok"]
        item = next(i for i in c.get("/api/library").json()["items"] if i["ids"] == [m1])
        assert item["watched"] and item["favorite"]
        assert c.post("/api/state", json={"ids": [m1]}).status_code == 400


def test_scan_rejects_missing_folder_and_open_unknown_id():
    with TestClient(app) as c:
        assert c.post("/api/scan", json={"folder": r"Z:\definitely\missing"}).status_code == 400
        assert c.post("/api/open", json={"id": 999999}).status_code == 404


def test_open_reports_missing_file_instead_of_pretending_success():
    m1, _ = _seed()
    with TestClient(app) as c:
        r = c.post("/api/open", json={"id": m1})
    assert r.status_code == 404 and "no longer on disk" in r.json()["error"]


def test_open_url_only_allows_key_signup_sites():
    with TestClient(app) as c:
        assert c.post("/api/open-url", json={"url": "https://evil.example.com"}).status_code == 400
        assert c.post("/api/open-url", json={"url": "file:///C:/Windows/notepad.exe"}).status_code == 400


def test_settings_rejects_bad_omdb_key_and_saves_good_one(monkeypatch):
    import server
    monkeypatch.setattr(server, "_check_omdb_key", lambda key: "bad" if key == "nope" else None)
    with TestClient(app) as c:
        assert c.post("/api/settings", json={"omdb": "nope"}).status_code == 400
        assert c.post("/api/settings", json={"omdb": "goodkey1"}).json()["ok"]
        body = c.get("/api/settings").json()
        assert body["omdb_set"] is True and body["omdb"] == "goodkey1"