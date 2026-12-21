import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from metadata import _fetch_poster, map_omdb_response, missing_metadata_rows, tmdb_auth_kwargs


OMDB_RESPONSE = {
    "Title": "Inception",
    "Year": "2010",
    "imdbID": "tt1375666",
    "imdbRating": "8.8",
    "imdbVotes": "2100000",
    "Genre": "Action, Sci-Fi",
    "Plot": "A thief who steals corporate secrets.",
    "Director": "Christopher Nolan",
    "Actors": "Leonardo DiCaprio, Joseph Gordon-Levitt",
    "Runtime": "148 min",
    "Poster": "https://example.com/poster.jpg",
    "Response": "True",
}


def test_map_omdb_response_extracts_core_fields():
    mapped = map_omdb_response(OMDB_RESPONSE)
    assert mapped["matched"] is True
    assert mapped["title"] == "Inception"
    assert mapped["year"] == 2010
    assert mapped["imdb_id"] == "tt1375666"
    assert mapped["imdb_rating"] == 8.8
    assert mapped["imdb_votes"] == 2100000
    assert mapped["genres"] == "Action, Sci-Fi"
    assert mapped["plot"] == "A thief who steals corporate secrets."
    assert mapped["poster"] == "https://example.com/poster.jpg"


def test_na_values_become_none_instead_of_crashing():
    mapped = map_omdb_response({
        "Response": "True",
        "Title": "Unreleased Film",
        "Year": "N/A",
        "imdbID": "tt0000000",
        "imdbRating": "N/A",
        "imdbVotes": "N/A",
        "Genre": "N/A",
        "Plot": "N/A",
        "Director": "N/A",
        "Actors": "N/A",
        "Runtime": "N/A",
        "Poster": "N/A",
    })
    assert mapped["matched"] is True
    assert mapped["imdb_rating"] is None
    assert mapped["poster"] is None


def test_tmdb_auth_detects_jwt_bearer_vs_v3_key():
    jwt_token = "eyJhbGciOiJIUzI1NiJ9.eyJhdWQiOiIxMjMifQ.signature"
    headers, params = tmdb_auth_kwargs(jwt_token)
    assert headers == {"Authorization": f"Bearer {jwt_token}"}
    assert params == {}

    headers2, params2 = tmdb_auth_kwargs("abcdef1234567890")
    assert headers2 == {}
    assert params2 == {"api_key": "abcdef1234567890"}


def test_fetch_poster_handles_both_poster_cases_and_validates_jpeg():
    fake_jpg = b"\xff\xd8\xff\xe0" + b"\x00" * 1000
    mock_resp = MagicMock()
    mock_resp.content = fake_jpg
    mock_resp.raise_for_status = MagicMock()

    with patch("metadata._download_poster", return_value="tt1375666.jpg") as dl:
        # Works with raw OMDb uppercase 'Poster'
        res1 = _fetch_poster("tt1375666", {"Poster": "https://img/a.jpg"}, {"omdb": "k", "tmdb": ""})
        assert res1 == "tt1375666"
        dl.assert_called_with("https://img/a.jpg", "tt1375666", client=None)

        # Works with mapped lowercase 'poster'
        res2 = _fetch_poster("tt1375666", {"poster": "https://img/b.jpg"}, {"omdb": "k", "tmdb": ""})
        assert res2 == "tt1375666"
        dl.assert_called_with("https://img/b.jpg", "tt1375666", client=None)


def test_missing_metadata_rows_selects_failed_and_incomplete():
    complete = {"id": 1, "status": "matched", "poster_local_path": "tt1", "plot": "p", "imdb_rating": 7.0}
    no_rating = {"id": 2, "status": "matched", "poster_local_path": "tt2", "plot": "p", "imdb_rating": None}
    no_poster = {"id": 3, "status": "matched", "poster_local_path": None, "plot": "p", "imdb_rating": 6.0}
    unmatched = {"id": 4, "status": "unmatched", "poster_local_path": None, "plot": None, "imdb_rating": None}
    error = {"id": 5, "status": "error", "poster_local_path": None, "plot": None, "imdb_rating": None}

    picked = [m["id"] for m in missing_metadata_rows([complete, no_rating, no_poster, unmatched, error])]
    assert picked == [2, 3, 4, 5]


def test_match_all_stops_immediately_on_401():
    import httpx
    from metadata import match_all

    req = httpx.Request("GET", "https://www.omdbapi.com/?apikey=bad&t=Test")
    resp = httpx.Response(401, request=req)
    err = httpx.HTTPStatusError("401 Unauthorized", request=req, response=resp)

    rows = [
        {"id": 1, "parsed_title": "Movie One", "parsed_year": 2020, "file_path": r"G:\Movies\One.mp4"},
        {"id": 2, "parsed_title": "Movie Two", "parsed_year": 2021, "file_path": r"G:\Movies\Two.mp4"},
        {"id": 3, "parsed_title": "Movie Three", "parsed_year": 2022, "file_path": r"G:\Movies\Three.mp4"},
    ]
    with (
        patch("metadata._get_api_keys", return_value={"omdb": "badkey", "tmdb": ""}),
        patch("metadata._query_omdb", side_effect=err),
        patch("metadata.update_movie"),
    ):
        stats = match_all(rows, max_workers=1)

    assert stats["stopped_reason"] == "OMDb daily limit reached or key rejected"
    assert stats["error"] == 1
