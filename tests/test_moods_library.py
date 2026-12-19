import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from library import build_items, library_stats
from moods import classify, split_genres


def test_split_genres_dedups_and_trims():
    assert split_genres("Action,  Sci-Fi, Action") == ["Action", "Sci-Fi"]
    assert split_genres(None) == []


def test_classify_uses_genres_and_synopsis():
    primary, moods = classify("Action, Sci-Fi", "A thief enters dreams to steal secrets from the mind.")
    assert primary == "mind"
    assert "mind" in moods

    primary, _ = classify("Comedy", "Two friends try to throw the most hilarious party.")
    assert primary == "feelgood"

    primary, _ = classify("Crime, Drama", "A mob family and its gangster underworld.")
    assert primary == "dark"


def test_classify_falls_back_when_nothing_matches():
    assert classify(None, None) == ("other", [])
    assert classify("Documentary", "Plain text.")[0] == "other"


def _row(i, **kw):
    base = {"id": i, "file_path": f"D:\\M\\{i}.mkv", "file_size_bytes": 1, "status": "matched",
            "media_type": "movie", "series_key": None}
    base.update(kw)
    return base


def test_build_items_merges_series_and_computes_stats():
    rows = [
        _row(1, title="Inception", year=2010, imdb_rating=8.8, genres="Action, Sci-Fi", plot="dream", runtime=148,
             watched=1, is_favorite=1),
        _row(2, title="Show", year=2020, imdb_rating=8.0, genres="Drama", media_type="tv", series_key="show", season=1, episode=1),
        _row(3, title="Show", year=2020, imdb_rating=8.2, genres="Drama", media_type="tv", series_key="show", season=1, episode=2),
    ]
    items = build_items(rows)
    assert len(items) == 2
    movie = next(i for i in items if i["kind"] == "movie")
    series = next(i for i in items if i["kind"] == "series")
    assert movie["watched"] and movie["favorite"]
    assert series["ids"] == [2, 3] and series["rating"] == 8.2 and series["episode_count"] == 2
    stats = library_stats(items)
    assert stats["total"] == 2 and stats["watched"] == 1 and stats["favorites"] == 1
