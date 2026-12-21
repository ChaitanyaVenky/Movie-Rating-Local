import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from scanner import (
    MIN_FILE_SIZE_BYTES,
    best_resolution,
    build_cards,
    extract_resolution,
    is_skippable,
    normalize_path,
    parse_movie_filename,
)


def test_parses_clean_release_group_filename():
    parsed = parse_movie_filename("Inception.2010.1080p.BluRay.x264-YIFY.mkv")
    assert parsed["title"] == "Inception"
    assert parsed["year"] == 2010
    assert parsed["media_type"] == "movie"
    assert parsed["resolution"] == "1080p"


def test_parses_dotted_title_with_bracketed_year():
    parsed = parse_movie_filename("The.Dark.Knight.(2008).WEB-DL.mkv")
    assert parsed["title"] == "The Dark Knight"
    assert parsed["year"] == 2008


def test_parses_bracketed_year_and_quality_token():
    parsed = parse_movie_filename("Interstellar [2014] 4K HDR.mp4")
    assert parsed["title"] == "Interstellar"
    assert parsed["year"] == 2014
    assert parsed["resolution"] == "4K"


def test_1080_without_p_is_not_misclassified_as_tv():
    # Regression: guessit previously treated "1080" as Season 10 Episode 80.
    parsed = parse_movie_filename("Gladiator.EXTENDED.2000.1080.BrRip.264.YIFY.mp4")
    assert parsed["media_type"] == "movie"
    assert parsed["title"] == "Gladiator"
    assert parsed["year"] == 2000
    assert parsed["season"] is None
    assert parsed["episode"] is None


def test_falls_back_to_parent_folder_for_bare_filename():
    parsed = parse_movie_filename("Inception.mkv", parent_folder="D:\\Movies\\Inception (2010)")
    assert parsed["title"] == "Inception"
    assert parsed["year"] == 2010


def test_detects_tv_episode_sxxexx():
    parsed = parse_movie_filename("Breaking.Bad.S01E05.1080p.WEBRip.mkv")
    assert parsed["media_type"] == "tv"
    assert parsed["season"] == 1
    assert parsed["episode"] == 5
    assert parsed["title"] == "Breaking Bad"
    assert parsed["series_key"] == "breaking_bad"


def test_detects_tv_episode_nxn():
    parsed = parse_movie_filename("The.Wire.1x03.720p.mkv")
    assert parsed["media_type"] == "tv"
    assert parsed["season"] == 1
    assert parsed["episode"] == 3
    assert parsed["title"] == "The Wire"
    assert parsed["series_key"] == "the_wire"


def test_detects_tv_from_season_folder_hint():
    parsed = parse_movie_filename("Episode.04.mkv", parent_folder="The Wire", season_hint=2)
    assert parsed["media_type"] == "tv"
    assert parsed["season"] == 2
    assert parsed["episode"] == 4
    assert parsed["title"] == "The Wire"
    assert parsed["series_key"] == "the_wire"


def test_normalize_path_unifies_slashes():
    assert normalize_path("E:/Movies/Gladiator (2000)/movie.mp4") == normalize_path(
        r"E:\Movies\Gladiator (2000)\movie.mp4"
    )


def test_extract_resolution_labels():
    assert extract_resolution("Movie.2160p.mkv") == "4K"
    assert extract_resolution("Movie.1080p.mkv") == "1080p"
    assert extract_resolution("Movie.720p.mkv") == "720p"
    assert extract_resolution("Movie.BluRay.mkv") is None


def test_skips_sample_and_small_files():
    assert is_skippable("Inception.sample.1080p.mkv", 500 * 1024 * 1024) is True
    assert is_skippable("Inception.mkv", MIN_FILE_SIZE_BYTES - 1) is True
    assert is_skippable("Inception.2010.1080p.BluRay.x264-YIFY.mkv", MIN_FILE_SIZE_BYTES) is False


def _ep(episode, title="Breaking Bad", season=1, rating=None, size=100, matched=None, **extra):
    if matched is None:
        matched = rating is not None
    row = {
        "id": episode,
        "media_type": "tv",
        "series_key": "breaking_bad",
        "season": season,
        "episode": episode,
        "title": title if matched else None,
        "parsed_title": title,
        "year": 2008 if matched else None,
        "parsed_year": 2008,
        "imdb_rating": rating,
        "file_size_bytes": size,
        "file_path": f"E:\\Movies\\Breaking Bad\\S01E0{episode}.mkv",
        "status": "matched" if matched else "unmatched",
        "resolution": None,
        "poster_local_path": None,
        "plot": None,
        "genres": None,
        "error_message": None,
    }
    row.update(extra)
    return row


def test_build_cards_groups_episodes_into_one_series_card():
    rows = [_ep(1, rating=9.0, size=1000), _ep(2, rating=9.0, size=2000), _ep(3, size=500)]
    cards = build_cards(rows)
    assert len(cards) == 1
    card = cards[0]
    assert card["kind"] == "series"
    assert card["episode_count"] == 3
    assert card["imdb_rating"] == 9.0
    assert card["ids"] == [1, 2, 3]


def test_best_resolution_picks_highest():
    assert best_resolution([{"resolution": "720p"}, {"resolution": "4K"}, {"resolution": "1080p"}]) == "4K"


def test_yts_10bit_and_who_am_i_parsing():
    assert parse_movie_filename(
        "By.Any.Means.2026.1080p.WEBRip.x265.10bit.AAC5.1-[YTS.GG]-[YTS.BZ].mp4",
        parent_folder="By Any Means (2026)",
    )["title"] == "By Any Means"
    assert parse_movie_filename(
        "Who.Am.I.1998.1080p.BluRay.x264.AAC-[YTS.MX].mp4",
        parent_folder="Movies",
    )["title"] == "Who Am I"
    assert parse_movie_filename(
        "Widows.2018.1080p.BluRay.x264-[YTS.AM].mp4",
        parent_folder="Movies",
    )["title"] == "Widows"


def test_skips_phone_and_whatsapp_clips():
    assert is_skippable("VID20261101142636.mp4", 500_000_000) is True
    assert is_skippable("VID-20260823-WA0002.mp4", 500_000_000) is True
    assert best_resolution([{"resolution": None}]) is None
