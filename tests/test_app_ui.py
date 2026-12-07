import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from database import delete_setting, init_db, set_settings, update_movie, upsert_movie
from streamlit.testing.v1 import AppTest

APP_PATH = os.path.join(os.path.dirname(__file__), "..", "movierating.py")


def _seed_movies():
    init_db()
    delete_setting("last_folder")
    m1 = upsert_movie(r"D:\TestUI\Inception.2010.mkv", "Inception.2010.mkv", 1000, "Inception", 2010)
    update_movie(m1["id"], {
        "status": "matched",
        "title": "Inception",
        "year": 2010,
        "imdb_rating": 8.8,
        "genres": "Action, Sci-Fi",
        "plot": "A thief enters dreams to steal corporate secrets.",
    })
    m2 = upsert_movie(r"D:\TestUI\Superbad.2007.mkv", "Superbad.2007.mkv", 1000, "Superbad", 2007)
    update_movie(m2["id"], {
        "status": "matched",
        "title": "Superbad",
        "year": 2007,
        "imdb_rating": 7.6,
        "genres": "Comedy",
        "plot": "Two high school seniors try to make the most of graduation.",
    })
    set_settings("last_folder", r"D:\TestUI")


def test_browse_button_updates_folder_input():
    _seed_movies()
    with patch("actions.pick_folder", return_value=r"D:\Movies\Picked"):
        at = AppTest.from_file(APP_PATH).run(timeout=30)
        assert not at.exception
        at.button(key="browse_btn").click().run(timeout=30)
        assert not at.exception
    assert at.text_input(key="folder_input").value == r"D:\Movies\Picked"


def test_browse_button_cancelled_keeps_value():
    _seed_movies()
    with patch("actions.pick_folder", return_value=None):
        at = AppTest.from_file(APP_PATH).run(timeout=30)
        assert not at.exception
        before = at.text_input(key="folder_input").value
        at.button(key="browse_btn").click().run(timeout=30)
        assert not at.exception
    assert at.text_input(key="folder_input").value == before


def test_renders_movies_sorted_by_rating_and_filters_by_search():
    _seed_movies()
    at = AppTest.from_file(APP_PATH).run(timeout=30)
    assert not at.exception
    markdowns = [m.value for m in at.markdown]
    inc_idx = next(i for i, v in enumerate(markdowns) if "Inception" in v)
    sup_idx = next(i for i, v in enumerate(markdowns) if "Superbad" in v)
    assert inc_idx < sup_idx  # 8.8 comes before 7.6

    at.text_input(key="search_input").set_value("graduation").run(timeout=30)
    assert not at.exception
    filtered_md = " ".join(m.value for m in at.markdown)
    assert "Superbad" in filtered_md
    assert "Inception" not in filtered_md
